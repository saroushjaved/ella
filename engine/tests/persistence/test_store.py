from __future__ import annotations

from datetime import datetime, timedelta, timezone
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from localforge.domain.attempt import Attempt, AttemptKind, AttemptStatus
from localforge.domain.events import BillingState
from localforge.domain.project import Project, ProjectStatus
from localforge.domain.task import (
    AcceptanceCriterion,
    DependencyType,
    Task,
    TaskContract,
    TaskDependency,
    TaskKind,
    TaskStatus,
    ValidationPolicy,
)
from localforge.errors import ConcurrentUpdateError, PersistenceError
from localforge.observability.events import EventAppender, EventDraft
from localforge.persistence.sqlite import SQLiteStore
from localforge.persistence.store import (
    BudgetCaps,
    BudgetRequest,
    ModelCallRecord,
    StateStore,
)

NOW = datetime(2026, 9, 16, tzinfo=timezone.utc)
SHA1 = "a" * 40
SHA256 = "b" * 64


def make_task(project_id, *, task_id=None, dependencies=()) -> Task:
    return Task(
        id=task_id or uuid4(),
        project_id=project_id,
        kind=TaskKind.IMPLEMENTATION,
        description="Implement a persisted task",
        priority=10,
        contract=TaskContract(objective="Implement it", expected_output="Verified code"),
        acceptance_criteria=(AcceptanceCriterion(id="tests", description="Tests pass"),),
        write_scope=("src",),
        validation_policy=ValidationPolicy(required_command_ids=("pytest",)),
        dependency_ids=tuple(dependencies),
        base_sha=SHA1,
        status=TaskStatus.PENDING,
        version=0,
    )


def test_project_task_dependency_and_attempt_round_trip(
    state_store: StateStore, project: Project
) -> None:
    state_store.create_project(project, plan={"tasks": 2})
    prerequisite = make_task(project.id)
    dependent = make_task(project.id, dependencies=(prerequisite.id,))
    dependency = TaskDependency(
        project_id=project.id,
        task_id=dependent.id,
        prerequisite_task_id=prerequisite.id,
        dependency_type=DependencyType.COMPLETION,
    )
    state_store.create_task(prerequisite)
    state_store.create_task(dependent, (dependency,))
    attempt = Attempt(
        id=uuid4(),
        task_id=prerequisite.id,
        ordinal=1,
        kind=AttemptKind.INITIAL,
        base_sha=SHA1,
        input_manifest_hash=SHA256,
        workspace_path="D:/state/worktrees/attempt",
        session_id=uuid4(),
        status=AttemptStatus.PREPARING,
        created_at=NOW,
    )
    state_store.create_attempt(attempt)

    assert state_store.get_project(project.id) == project
    assert state_store.get_task(prerequisite.id) == prerequisite
    assert state_store.get_task(dependent.id) == dependent
    assert state_store.get_attempt(attempt.id) == attempt


def test_optimistic_versions_and_attempt_session_fence(
    state_store: StateStore, project: Project
) -> None:
    state_store.create_project(project)
    updated_project = Project(**{
        **project.model_dump(), "status": ProjectStatus.RUNNING, "version": 1,
        "updated_at": NOW + timedelta(seconds=1),
    })
    state_store.save_project(updated_project, expected_version=0)
    with pytest.raises(ConcurrentUpdateError):
        state_store.save_project(updated_project, expected_version=0)

    task = make_task(project.id)
    state_store.create_task(task)
    blocked = Task(**{**task.model_dump(), "status": TaskStatus.BLOCKED, "version": 1})
    state_store.save_task(blocked, (), expected_version=0)
    with pytest.raises(ConcurrentUpdateError):
        state_store.save_task(blocked, (), expected_version=0)
    attempt = Attempt(
        id=uuid4(), task_id=task.id, ordinal=1, kind=AttemptKind.INITIAL,
        base_sha=SHA1, input_manifest_hash=SHA256,
        workspace_path="D:/state/worktrees/attempt", session_id=uuid4(),
        status=AttemptStatus.PREPARING, created_at=NOW,
    )
    state_store.create_attempt(attempt)
    running = Attempt(**{
        **attempt.model_dump(), "status": AttemptStatus.RUNNING,
        "started_at": NOW + timedelta(seconds=1), "version": 1,
    })
    with pytest.raises(ConcurrentUpdateError, match="session"):
        state_store.save_attempt(running, expected_version=0, expected_session_id=uuid4())
    state_store.save_attempt(running, expected_version=0, expected_session_id=attempt.session_id)
    assert state_store.get_attempt(attempt.id) == running
    with pytest.raises(ConcurrentUpdateError):
        state_store.save_attempt(running, expected_version=0, expected_session_id=attempt.session_id)


def test_project_plan_document_and_metadata_update_atomically(
    state_store: StateStore, project: Project
) -> None:
    state_store.create_project(project, plan={"revision": 1})
    running = Project(**{
        **project.model_dump(), "status": ProjectStatus.RUNNING, "version": 1,
        "updated_at": NOW + timedelta(seconds=1),
    })
    state_store.save_project(running, expected_version=0)
    assert state_store.get_project_plan(project.id) == {"revision": 1}

    metadata_only = Project(**{
        **running.model_dump(), "plan_version": 2, "architecture_hash": "c" * 64,
        "version": 2, "updated_at": NOW + timedelta(seconds=2),
    })
    with pytest.raises(ValueError, match="atomic plan document"):
        state_store.save_project(metadata_only, expected_version=1)
    assert state_store.get_project(project.id) == running

    state_store.save_project(
        metadata_only, expected_version=1, plan={"revision": 2, "tasks": 3}
    )
    assert state_store.get_project(project.id) == metadata_only
    assert state_store.get_project_plan(project.id) == {"revision": 2, "tasks": 3}


def test_identity_and_provenance_fields_are_immutable(
    state_store: StateStore, project: Project
) -> None:
    state_store.create_project(project)
    moved_project = Project(**{
        **project.model_dump(), "repository_path": "D:/work/moved", "version": 1,
        "updated_at": NOW + timedelta(seconds=1),
    })
    with pytest.raises(ValueError, match="repository"):
        state_store.save_project(moved_project, expected_version=0)

    task = make_task(project.id)
    state_store.create_task(task)
    reparented = Task(**{**task.model_dump(), "parent_id": uuid4(), "version": 1})
    with pytest.raises(ValueError, match="project, parent, and kind"):
        state_store.save_task(reparented, (), expected_version=0)

    attempt = Attempt(
        id=uuid4(), task_id=task.id, ordinal=1, kind=AttemptKind.INITIAL,
        base_sha=SHA1, input_manifest_hash=SHA256,
        workspace_path="D:/state/worktrees/immutable", session_id=uuid4(),
        status=AttemptStatus.PREPARING, created_at=NOW,
    )
    state_store.create_attempt(attempt)
    rewritten = Attempt(**{
        **attempt.model_dump(), "base_sha": "d" * 40, "version": 1,
    })
    with pytest.raises(ValueError, match="provenance"):
        state_store.save_attempt(
            rewritten, expected_version=0, expected_session_id=attempt.session_id
        )


def test_cross_project_dependency_is_rejected(
    state_store: StateStore, project: Project
) -> None:
    state_store.create_project(project)
    other = Project(**{**project.model_dump(), "id": uuid4(), "repository_path": "D:/work/other"})
    state_store.create_project(other)
    prerequisite = make_task(other.id)
    dependent = make_task(project.id, dependencies=(prerequisite.id,))
    state_store.create_task(prerequisite)
    dependency = TaskDependency(
        project_id=project.id, task_id=dependent.id,
        prerequisite_task_id=prerequisite.id,
    )
    with pytest.raises(PersistenceError, match="FOREIGN KEY"):
        state_store.create_task(dependent, (dependency,))
    assert state_store.get_task(dependent.id) is None


def test_save_task_rejects_dependency_rows_owned_by_another_task(
    state_store: StateStore, project: Project
) -> None:
    state_store.create_project(project)
    prerequisite = make_task(project.id)
    target = make_task(project.id)
    other = make_task(project.id)
    state_store.create_task(prerequisite)
    state_store.create_task(target)
    state_store.create_task(other)
    updated = Task(**{
        **target.model_dump(), "dependency_ids": (prerequisite.id,), "version": 1,
    })
    wrong_owner = TaskDependency(
        project_id=project.id, task_id=other.id,
        prerequisite_task_id=prerequisite.id,
    )
    with pytest.raises(ValueError, match="does not belong"):
        state_store.save_task(updated, (wrong_owner,), expected_version=0)


def test_get_task_uses_one_consistent_read_snapshot(
    state_store: StateStore, project: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    state_store.create_project(project)
    first_prerequisite = make_task(project.id)
    second_prerequisite = make_task(project.id)
    target = make_task(project.id, dependencies=(first_prerequisite.id,))
    state_store.create_task(first_prerequisite)
    state_store.create_task(second_prerequisite)
    state_store.create_task(target, (TaskDependency(
        project_id=project.id, task_id=target.id,
        prerequisite_task_id=first_prerequisite.id,
    ),))
    replacement = Task(**{
        **target.model_dump(), "dependency_ids": (second_prerequisite.id,), "version": 1,
    })
    replacement_dependency = TaskDependency(
        project_id=project.id, task_id=target.id,
        prerequisite_task_id=second_prerequisite.id,
    )
    writer_db = SQLiteStore(state_store.database.state_root)
    writer = StateStore(writer_db)
    original = state_store.database.read_transaction

    @contextmanager
    def interleaved_snapshot():
        with original() as connection:
            class Proxy:
                interleaved = False

                def execute(self, sql, parameters=()):
                    cursor = connection.execute(sql, parameters)
                    if not self.interleaved and sql.lstrip().startswith("SELECT * FROM tasks"):
                        self.interleaved = True
                        writer.save_task(
                            replacement, (replacement_dependency,), expected_version=0
                        )
                    return cursor

            yield Proxy()

    monkeypatch.setattr(state_store.database, "read_transaction", interleaved_snapshot)
    try:
        observed = state_store.get_task(target.id)
        assert observed == target
        assert writer.get_task(target.id) == replacement
    finally:
        writer_db.close()


def test_model_call_round_trip(state_store: StateStore, project: Project) -> None:
    state_store.create_project(project)
    call = ModelCallRecord(
        id=uuid4(), project_id=project.id, role="worker", provider="fake",
        model="scripted", request_key="call-one", reserved_input_tokens=100,
        reserved_output_tokens=20, reserved_cost_microusd=0,
        usage={"input_tokens": 90, "output_tokens": 10},
        price_snapshot={"input_microusd_per_token": 0},
        billing_state=BillingState.SETTLED, version=0,
        created_at=NOW, updated_at=NOW,
    )
    state_store.create_model_call(call)
    assert state_store.get_model_call(call.id) == call


def test_model_call_must_match_budget_reservation(
    state_store: StateStore, project: Project
) -> None:
    state_store.create_project(project)
    request = BudgetRequest(
        reservation_id=uuid4(), project_id=project.id, request_key="reserved-call",
        reserved_input_tokens=100, reserved_output_tokens=20,
        reserved_cost_microusd=500,
    )
    reservation = state_store.reserve_budget(request, BudgetCaps(
        max_calls_per_project=1, max_input_tokens_per_call=100,
        max_output_tokens_per_call=20, max_project_cost_microusd=500,
        max_global_cost_microusd_per_day=500,
    ))
    mismatched = ModelCallRecord(
        id=uuid4(), project_id=project.id, reservation_id=reservation.id,
        role="supervisor", provider="mock", model="mock-astra",
        request_key=request.request_key, reserved_input_tokens=101,
        reserved_output_tokens=20, reserved_cost_microusd=500,
        price_snapshot={}, billing_state=BillingState.RESERVED,
        version=0, created_at=NOW, updated_at=NOW,
    )
    with pytest.raises(PersistenceError, match="does not match"):
        state_store.create_model_call(mismatched)


def test_attempt_version_is_nonnegative() -> None:
    with pytest.raises(ValidationError, match="version"):
        Attempt(
            id=uuid4(), task_id=uuid4(), ordinal=1, kind=AttemptKind.INITIAL,
            base_sha=SHA1, input_manifest_hash=SHA256,
            workspace_path="D:/state/worktrees/attempt", session_id=uuid4(),
            status=AttemptStatus.PREPARING, version=-1, created_at=NOW,
        )


def test_only_one_live_attempt_per_task(state_store: StateStore, project: Project) -> None:
    state_store.create_project(project)
    task = make_task(project.id)
    state_store.create_task(task)
    first = Attempt(
        id=uuid4(), task_id=task.id, ordinal=1, kind=AttemptKind.INITIAL,
        base_sha=SHA1, input_manifest_hash=SHA256,
        workspace_path="D:/state/worktrees/one", session_id=uuid4(),
        status=AttemptStatus.PREPARING, created_at=NOW,
    )
    second = Attempt(
        id=uuid4(), task_id=task.id, ordinal=2, kind=AttemptKind.LOCAL_REPAIR,
        previous_attempt_id=first.id, base_sha=SHA1, input_manifest_hash=SHA256,
        workspace_path="D:/state/worktrees/two", session_id=uuid4(),
        status=AttemptStatus.PREPARING, created_at=NOW,
    )
    state_store.create_attempt(first)
    with pytest.raises(PersistenceError, match="UNIQUE"):
        state_store.create_attempt(second)


def test_all_m2_records_survive_restart(tmp_path: Path, project: Project) -> None:
    root = tmp_path / "complete-restart"
    database = SQLiteStore(root)
    store = StateStore(database, clock=lambda: NOW)
    store.create_project(project, plan={"version": 1})
    task = make_task(project.id)
    store.create_task(task)
    attempt = Attempt(
        id=uuid4(), task_id=task.id, ordinal=1, kind=AttemptKind.INITIAL,
        base_sha=SHA1, input_manifest_hash=SHA256,
        workspace_path="D:/state/worktrees/restart", session_id=uuid4(),
        status=AttemptStatus.PREPARING, created_at=NOW,
    )
    store.create_attempt(attempt)
    request = BudgetRequest(
        reservation_id=uuid4(), project_id=project.id, task_id=task.id,
        request_key="restart-call", reserved_input_tokens=100,
        reserved_output_tokens=20, reserved_cost_microusd=500,
    )
    reservation = store.reserve_budget(request, BudgetCaps(
        max_calls_per_project=6, max_input_tokens_per_call=20_000,
        max_output_tokens_per_call=3_000, max_project_cost_microusd=3_000_000,
        max_global_cost_microusd_per_day=10_000_000,
    ))
    call = ModelCallRecord(
        id=uuid4(), project_id=project.id, task_id=task.id,
        attempt_id=attempt.id, reservation_id=reservation.id,
        role="supervisor", provider="mock", model="mock-astra",
        request_key=request.request_key,
        reserved_input_tokens=request.reserved_input_tokens,
        reserved_output_tokens=request.reserved_output_tokens,
        reserved_cost_microusd=request.reserved_cost_microusd,
        price_snapshot={"version": 1}, billing_state=BillingState.RESERVED,
        version=0, created_at=NOW, updated_at=NOW,
    )
    store.create_model_call(call)
    event = EventAppender(database).append(EventDraft(
        event_id=uuid4(), project_id=project.id, task_id=task.id,
        attempt_id=attempt.id, entity_type="attempt", entity_id=attempt.id,
        event_type="attempt_started", entity_version=0, occurred_at=NOW, payload={},
    ))
    database.close()

    reopened = SQLiteStore(root)
    try:
        recovered = StateStore(reopened, clock=lambda: NOW)
        assert recovered.get_project(project.id) == project
        assert recovered.get_task(task.id) == task
        assert recovered.get_attempt(attempt.id) == attempt
        assert recovered.get_budget_reservation(reservation.id) == reservation
        assert recovered.get_model_call(call.id) == call
        assert EventAppender(reopened).list_project(project.id) == (event,)
    finally:
        reopened.close()
