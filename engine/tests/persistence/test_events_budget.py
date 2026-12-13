from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from localforge.domain.project import Project, ProjectStatus
from localforge.errors import BudgetExceededError, PersistenceError
from localforge.observability.events import EventAppender, EventDraft
from localforge.persistence.sqlite import SQLiteStore
from localforge.persistence.store import BudgetCaps, BudgetRequest, StateStore

NOW = datetime(2026, 9, 16, tzinfo=timezone.utc)


def test_event_sequences_are_monotonic_and_persisted(
    state_store: StateStore, project: Project
) -> None:
    state_store.create_project(project)
    appender = EventAppender(state_store.database)
    first = appender.append(EventDraft(
        event_id=uuid4(), project_id=project.id, entity_type="project",
        entity_id=project.id, event_type="project_created", entity_version=0,
        occurred_at=NOW, payload={"status": "ready"},
    ))
    second = appender.append(EventDraft(
        event_id=uuid4(), project_id=project.id, entity_type="project",
        entity_id=project.id, event_type="plan_accepted", entity_version=0,
        occurred_at=NOW, payload={"plan_version": 1},
    ))
    assert second.sequence == first.sequence + 1
    assert appender.list_project(project.id) == (first, second)
    assert appender.list_project(project.id, after_sequence=first.sequence) == (second,)


def test_event_can_commit_atomically_with_state_write(
    state_store: StateStore, project: Project
) -> None:
    state_store.create_project(project)
    draft = EventDraft(
        event_id=uuid4(), project_id=project.id, entity_type="project",
        entity_id=project.id, event_type="pause_requested", entity_version=1,
        occurred_at=NOW, payload={},
    )
    appender = EventAppender(state_store.database)
    updated = Project(**{
        **project.model_dump(), "status": ProjectStatus.RUNNING, "version": 1,
        "updated_at": NOW + timedelta(seconds=1),
    })
    try:
        with state_store.database.transaction() as tx:
            state_store.save_project(updated, expected_version=0, transaction=tx)
            appender.append(draft, transaction=tx)
            raise RuntimeError("crash before commit")
    except RuntimeError:
        pass
    assert state_store.get_project(project.id).version == 0
    assert appender.list_project(project.id) == ()

    with state_store.database.transaction() as tx:
        state_store.save_project(updated, expected_version=0, transaction=tx)
        event = appender.append(draft, transaction=tx)
    assert state_store.get_project(project.id) == updated
    assert appender.list_project(project.id) == (event,)


def test_event_rejects_transaction_from_another_database(
    tmp_path: Path, state_store: StateStore, project: Project
) -> None:
    state_store.create_project(project)
    other = SQLiteStore(tmp_path / "other-state")
    draft = EventDraft(
        event_id=uuid4(), project_id=project.id, entity_type="project",
        entity_id=project.id, event_type="project_created", entity_version=0,
        occurred_at=NOW, payload={},
    )
    try:
        with other.transaction() as transaction:
            with pytest.raises(PersistenceError, match="another SQLiteStore"):
                EventAppender(state_store.database).append(draft, transaction=transaction)
    finally:
        other.close()


def test_event_rejects_cross_project_task_association(
    state_store: StateStore, project: Project
) -> None:
    state_store.create_project(project)
    other = Project(**{
        **project.model_dump(), "id": uuid4(), "repository_path": "D:/work/event-other",
    })
    state_store.create_project(other)
    from localforge.domain.task import (
        AcceptanceCriterion, Task, TaskContract, TaskKind, TaskStatus, ValidationPolicy,
    )

    task = Task(
        id=uuid4(), project_id=other.id, kind=TaskKind.IMPLEMENTATION,
        description="Other project task", priority=1,
        contract=TaskContract(objective="Other", expected_output="Other"),
        acceptance_criteria=(AcceptanceCriterion(id="test", description="Pass"),),
        write_scope=("src",),
        validation_policy=ValidationPolicy(required_command_ids=("pytest",)),
        base_sha="a" * 40, status=TaskStatus.PENDING, version=0,
    )
    state_store.create_task(task)
    draft = EventDraft(
        event_id=uuid4(), project_id=project.id, task_id=task.id,
        entity_type="task", entity_id=task.id, event_type="task_claimed",
        entity_version=0, occurred_at=NOW, payload={},
    )
    with pytest.raises(PersistenceError, match="FOREIGN KEY"):
        EventAppender(state_store.database).append(draft)


def test_concurrent_event_sequences_are_unique_and_increasing(
    tmp_path: Path, project: Project
) -> None:
    root = tmp_path / "event-race"
    first_db = SQLiteStore(root)
    first_store = StateStore(first_db)
    first_store.create_project(project)
    second_db = SQLiteStore(root)
    appenders = (EventAppender(first_db), EventAppender(second_db))
    barrier = threading.Barrier(2)
    failures: list[BaseException] = []

    def append_many(appender: EventAppender, offset: int) -> None:
        try:
            barrier.wait()
            for index in range(20):
                appender.append(EventDraft(
                    event_id=uuid4(), project_id=project.id, entity_type="project",
                    entity_id=project.id, event_type="race_event", entity_version=0,
                    occurred_at=NOW, payload={"index": offset + index},
                ))
        except BaseException as exc:
            failures.append(exc)

    threads = [
        threading.Thread(target=append_many, args=(appenders[0], 0)),
        threading.Thread(target=append_many, args=(appenders[1], 20)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    try:
        assert not failures
        assert all(not thread.is_alive() for thread in threads)
        events = appenders[0].list_project(project.id, limit=100)
        assert tuple(event.sequence for event in events) == tuple(range(1, 41))
    finally:
        second_db.close()
        first_db.close()


def test_budget_reservation_race_admits_only_one_call(
    tmp_path: Path, project: Project
) -> None:
    root = tmp_path / "budget-race"
    db_one = SQLiteStore(root)
    store_one = StateStore(db_one, clock=lambda: NOW)
    store_one.create_project(project)
    db_two = SQLiteStore(root)
    store_two = StateStore(db_two, clock=lambda: NOW)
    barrier = threading.Barrier(2)
    results: list[str] = []
    result_lock = threading.Lock()
    caps = BudgetCaps(
        max_calls_per_project=1,
        max_input_tokens_per_call=20_000,
        max_output_tokens_per_call=3_000,
        max_project_cost_microusd=3_000_000,
        max_global_cost_microusd_per_day=10_000_000,
    )

    def reserve(store: StateStore, suffix: str) -> None:
        request = BudgetRequest(
            reservation_id=uuid4(), project_id=project.id,
            request_key=f"request-{suffix}", reserved_input_tokens=20_000,
            reserved_output_tokens=3_000, reserved_cost_microusd=1_000_000,
        )
        barrier.wait()
        try:
            store.reserve_budget(request, caps)
            result = "reserved"
        except BudgetExceededError:
            result = "blocked"
        with result_lock:
            results.append(result)

    first = threading.Thread(target=reserve, args=(store_one, "one"))
    second = threading.Thread(target=reserve, args=(store_two, "two"))
    first.start()
    second.start()
    first.join(10)
    second.join(10)
    try:
        assert not first.is_alive() and not second.is_alive()
        assert sorted(results) == ["blocked", "reserved"]
        assert db_one.fetch_one("SELECT COUNT(*) AS count FROM budget_reservations")["count"] == 1
    finally:
        db_two.close()
        db_one.close()


def test_reservation_request_key_is_idempotent(
    state_store: StateStore, project: Project
) -> None:
    state_store.create_project(project)
    request = BudgetRequest(
        reservation_id=uuid4(), project_id=project.id, request_key="same-request",
        reserved_input_tokens=100, reserved_output_tokens=10,
        reserved_cost_microusd=50,
    )
    caps = BudgetCaps(
        max_calls_per_project=1, max_input_tokens_per_call=100,
        max_output_tokens_per_call=10, max_project_cost_microusd=50,
        max_global_cost_microusd_per_day=50,
    )
    first = state_store.reserve_budget(request, caps)
    second = state_store.reserve_budget(request, caps)
    assert first == second
    changed = BudgetRequest(**{
        **request.model_dump(), "reserved_input_tokens": 101,
    })
    with pytest.raises(PersistenceError, match="different reservation data"):
        state_store.reserve_budget(changed, caps)


def test_budget_bucket_and_timestamp_use_trusted_store_clock(
    state_store: StateStore, project: Project
) -> None:
    state_store.create_project(project)
    reservation = state_store.reserve_budget(
        BudgetRequest(
            reservation_id=uuid4(), project_id=project.id, request_key="trusted-time",
            reserved_input_tokens=1, reserved_output_tokens=1,
            reserved_cost_microusd=1,
        ),
        BudgetCaps(
            max_calls_per_project=1, max_input_tokens_per_call=1,
            max_output_tokens_per_call=1, max_project_cost_microusd=1,
            max_global_cost_microusd_per_day=1,
        ),
    )
    assert reservation.day_utc == NOW.date()
    assert reservation.created_at == NOW
    assert reservation.updated_at == NOW


def test_budget_limits_are_inclusive_and_fail_closed(
    state_store: StateStore, project: Project
) -> None:
    state_store.create_project(project)
    other = Project(**{
        **project.model_dump(), "id": uuid4(), "repository_path": "D:/work/budget-other",
    })
    state_store.create_project(other)
    caps = BudgetCaps(
        max_calls_per_project=3, max_input_tokens_per_call=100,
        max_output_tokens_per_call=10, max_project_cost_microusd=100,
        max_global_cost_microusd_per_day=150,
    )
    exact = state_store.reserve_budget(
        BudgetRequest(
            reservation_id=uuid4(), project_id=project.id, request_key="exact-caps",
            reserved_input_tokens=100, reserved_output_tokens=10,
            reserved_cost_microusd=100,
        ),
        caps,
    )
    assert exact.reserved_cost_microusd == 100

    with pytest.raises(BudgetExceededError, match="input token"):
        state_store.reserve_budget(
            BudgetRequest(
                reservation_id=uuid4(), project_id=other.id, request_key="too-much-input",
                reserved_input_tokens=101, reserved_output_tokens=1,
                reserved_cost_microusd=1,
            ),
            caps,
        )
    with pytest.raises(BudgetExceededError, match="project cost"):
        state_store.reserve_budget(
            BudgetRequest(
                reservation_id=uuid4(), project_id=project.id, request_key="project-over",
                reserved_input_tokens=1, reserved_output_tokens=1,
                reserved_cost_microusd=1,
            ),
            caps,
        )
    with pytest.raises(BudgetExceededError, match="global daily"):
        state_store.reserve_budget(
            BudgetRequest(
                reservation_id=uuid4(), project_id=other.id, request_key="global-over",
                reserved_input_tokens=1, reserved_output_tokens=1,
                reserved_cost_microusd=51,
            ),
            caps,
        )
