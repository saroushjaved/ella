from __future__ import annotations

import threading
import sqlite3
import time
from pathlib import Path
from uuid import uuid4

import pytest

from localforge.domain.project import Project
from localforge.errors import PersistenceError
from localforge.persistence.migrations import SCHEMA_VERSION
from localforge.persistence.sqlite import SQLiteStore
from localforge.persistence.store import StateStore


def test_migration_enables_required_pragmas_and_tables(database: SQLiteStore) -> None:
    pragmas = database.pragma_snapshot()
    assert pragmas == {
        "foreign_keys": 1,
        "journal_mode": "wal",
        "query_only": 1,
        "user_version": SCHEMA_VERSION,
        "synchronous": 2,
        "busy_timeout": 5000,
    }
    names = {row["name"] for row in database.fetch_all("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {
        "projects", "tasks", "task_dependencies", "attempts", "agent_runs",
        "tool_calls", "verification_runs", "integrations", "model_calls",
        "budget_reservations", "escalations", "artifacts", "events",
        "schema_migrations",
    } <= names
    indexes = {row["name"] for row in database.fetch_all("SELECT name FROM sqlite_master WHERE type='index'")}
    assert {
        "one_live_attempt_per_task", "attempts_by_status", "tasks_by_status_priority",
        "dependencies_by_prerequisite", "model_calls_by_billing",
        "integrations_by_state", "events_by_project_sequence", "events_by_entity",
    } <= indexes
    task_columns = {row["name"] for row in database.fetch_all("PRAGMA table_info(tasks)")}
    assert {"created_at", "updated_at"} <= task_columns


def test_foreign_keys_and_transaction_rollback_are_enforced(database: SQLiteStore) -> None:
    with pytest.raises(PersistenceError, match="FOREIGN KEY"):
        with database.transaction() as tx:
            tx.execute(
                """
                INSERT INTO budget_reservations(
                    id, project_id, request_key, reserved_input_tokens,
                    reserved_output_tokens, reserved_cost_microusd, state,
                    day_utc, version, created_at, updated_at
                ) VALUES (?, ?, ?, 1, 1, 1, 'reserved', '2026-09-16', 0, ?, ?)
                """,
                (str(uuid4()), str(uuid4()), "invalid-fk", "2026-09-16T00:00:00Z", "2026-09-16T00:00:00Z"),
            )
    assert database.fetch_one("SELECT COUNT(*) AS count FROM budget_reservations")["count"] == 0

    with pytest.raises(RuntimeError):
        with database.transaction() as tx:
            tx.execute("INSERT INTO schema_migrations(version, applied_at) VALUES (99, 'x')")
            raise RuntimeError("force rollback")
    assert database.fetch_one("SELECT version FROM schema_migrations WHERE version=99") is None


def test_nested_transactions_and_close_during_write_fail_closed(database: SQLiteStore) -> None:
    with database.transaction() as tx:
        with pytest.raises(PersistenceError, match="nested"):
            with database.transaction():
                pass
        with pytest.raises(PersistenceError, match="cannot close"):
            database.close()
        tx.execute("SELECT 1")


def test_transaction_cannot_cross_thread_boundary(database: SQLiteStore) -> None:
    failures: list[BaseException] = []
    with database.transaction() as transaction:
        thread = threading.Thread(
            target=lambda: _capture_failure(
                failures, lambda: transaction.execute("SELECT 1")
            )
        )
        thread.start()
        thread.join(5)
        assert not thread.is_alive()
        assert len(failures) == 1
        assert isinstance(failures[0], PersistenceError)
        assert "owning thread" in str(failures[0])
        transaction.execute("SELECT 1")


def _capture_failure(
    failures: list[BaseException], operation: object,
) -> None:
    try:
        operation()  # type: ignore[operator]
    except BaseException as exc:
        failures.append(exc)


def test_busy_begin_is_bounded_and_uses_typed_error(tmp_path: Path) -> None:
    root = tmp_path / "busy"
    first = SQLiteStore(root, busy_timeout_ms=50)
    second = SQLiteStore(root, busy_timeout_ms=50)
    try:
        with first.transaction():
            started = time.monotonic()
            with pytest.raises(PersistenceError, match="begin SQLite write"):
                with second.transaction():
                    pass
            assert time.monotonic() - started < 1.0
    finally:
        second.close()
        first.close()


def test_read_only_status_sees_committed_snapshot_during_write(
    database: SQLiteStore, state_store: StateStore, project: Project
) -> None:
    state_store.create_project(project)
    with database.transaction() as tx:
        tx.execute("UPDATE projects SET objective='uncommitted' WHERE id=?", (str(project.id),))
        with database.read_connection() as reader:
            assert reader.execute(
                "SELECT objective FROM projects WHERE id=?", (str(project.id),)
            ).fetchone()[0] == project.objective
            with pytest.raises(Exception, match="readonly|read-only"):
                reader.execute("UPDATE projects SET objective='forbidden'")
    assert state_store.get_project(project.id).objective == "uncommitted"


def test_single_store_serializes_concurrent_writers(database: SQLiteStore) -> None:
    first_entered = threading.Event()
    release_first = threading.Event()
    second_entered = threading.Event()

    def first() -> None:
        with database.transaction():
            first_entered.set()
            assert release_first.wait(5)

    def second() -> None:
        assert first_entered.wait(5)
        with database.transaction():
            second_entered.set()

    thread_one = threading.Thread(target=first)
    thread_two = threading.Thread(target=second)
    thread_one.start()
    thread_two.start()
    assert first_entered.wait(5)
    assert not second_entered.wait(0.1)
    release_first.set()
    thread_one.join(5)
    thread_two.join(5)
    assert not thread_one.is_alive() and not thread_two.is_alive()
    assert second_entered.is_set()


def test_database_survives_close_and_reopen(tmp_path: Path, project: Project) -> None:
    root = tmp_path / "restart-state"
    first = SQLiteStore(root)
    StateStore(first).create_project(project, plan={"version": 1})
    first.close()

    second = SQLiteStore(root)
    try:
        assert StateStore(second).get_project(project.id) == project
        assert StateStore(second).get_project_plan(project.id) == {"version": 1}
    finally:
        second.close()


def test_project_history_is_not_cascade_deleted(
    database: SQLiteStore, state_store: StateStore, project: Project
) -> None:
    state_store.create_project(project)
    task_id = uuid4()
    from localforge.domain.task import (
        AcceptanceCriterion, Task, TaskContract, TaskKind, TaskStatus, ValidationPolicy,
    )

    state_store.create_task(Task(
        id=task_id, project_id=project.id, kind=TaskKind.IMPLEMENTATION,
        description="Retained task", priority=1,
        contract=TaskContract(objective="Retain", expected_output="History"),
        acceptance_criteria=(AcceptanceCriterion(id="retained", description="Retained"),),
        write_scope=("src",),
        validation_policy=ValidationPolicy(required_command_ids=("pytest",)),
        base_sha="a" * 40, status=TaskStatus.PENDING, version=0,
    ))
    with pytest.raises(PersistenceError, match="FOREIGN KEY"):
        with database.transaction() as transaction:
            transaction.execute("DELETE FROM projects WHERE id=?", (str(project.id),))
    assert state_store.get_project(project.id) == project


def test_newer_database_schema_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "future-schema"
    initial = SQLiteStore(root)
    path = initial.database_path
    initial.close()
    connection = sqlite3.connect(path)
    connection.execute(f"PRAGMA user_version={SCHEMA_VERSION + 1}")
    connection.close()
    with pytest.raises(PersistenceError, match="newer than supported"):
        SQLiteStore(root)
