from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from localforge.domain.project import (
    Project,
    ProjectProfile,
    ProjectStatus,
    SupervisorPolicySnapshot,
)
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
from localforge.errors import ConcurrentUpdateError, InvalidTransitionError, PersistenceError
from localforge.persistence.sqlite import SQLiteStore
from localforge.persistence.store import StateStore
from localforge.repository.integration import (
    IntegrationRecord,
    IntegrationState,
    IntegrationStore,
)

NOW = datetime(2026, 9, 18, tzinfo=timezone.utc)
BASE_SHA = "1" * 40
CANDIDATE_SHA = "2" * 40
TRIAL_SHA = "3" * 40


def make_project() -> Project:
    return Project(
        id=uuid4(),
        objective="Test integration intent persistence",
        repository_path="D:/work/integration-fixture",
        profile=ProjectProfile.PYTHON_CLI,
        initial_sha=BASE_SHA,
        integration_ref="refs/localforge/integration",
        integration_tip=BASE_SHA,
        plan_version=1,
        architecture_hash="a" * 64,
        policy_snapshot={},
        supervisor_policy=SupervisorPolicySnapshot(
            enabled=False,
            automatic=False,
            max_calls_per_project=0,
            max_input_tokens_per_call=1,
            max_output_tokens_per_call=1,
            max_project_cost_usd=0,
        ),
        status=ProjectStatus.RUNNING,
        version=0,
        created_at=NOW,
        updated_at=NOW,
    )


def make_task(project_id, *, dependency_ids=(), status=TaskStatus.CANDIDATE) -> Task:
    return Task(
        id=uuid4(),
        project_id=project_id,
        kind=TaskKind.IMPLEMENTATION,
        description="Integrate a verified candidate",
        priority=1,
        contract=TaskContract(objective="Integrate", expected_output="Published tree"),
        acceptance_criteria=(AcceptanceCriterion(id="tests", description="Tests pass"),),
        write_scope=("src",),
        validation_policy=ValidationPolicy(required_command_ids=("pytest",)),
        dependency_ids=tuple(dependency_ids),
        base_sha=BASE_SHA,
        candidate_sha=(
            CANDIDATE_SHA
            if status in {TaskStatus.CANDIDATE, TaskStatus.INTEGRATING}
            else None
        ),
        status=status,
        version=0,
    )


def make_integration(project_id, task_id) -> IntegrationRecord:
    return IntegrationRecord(
        id=uuid4(),
        project_id=project_id,
        task_id=task_id,
        candidate_sha=CANDIDATE_SHA,
        expected_old_sha=BASE_SHA,
        operation_key=f"integrate:{task_id}:{CANDIDATE_SHA}",
        state=IntegrationState.PREPARING,
        version=0,
        created_at=NOW,
        updated_at=NOW,
    )


@pytest.fixture
def stores(tmp_path: Path):
    database = SQLiteStore(tmp_path / "integration-state")
    state_store = StateStore(database, clock=lambda: NOW)
    project = make_project()
    task = make_task(project.id)
    state_store.create_project(project)
    state_store.create_task(task)
    try:
        yield state_store, IntegrationStore(database), project, task
    finally:
        database.close()


def test_dependency_read_preserves_persisted_order_and_type(tmp_path: Path) -> None:
    database = SQLiteStore(tmp_path / "dependency-state")
    store = StateStore(database, clock=lambda: NOW)
    project = make_project()
    first = make_task(project.id, status=TaskStatus.PENDING)
    second = make_task(project.id, status=TaskStatus.PENDING)
    target = make_task(
        project.id,
        dependency_ids=(second.id, first.id),
        status=TaskStatus.PENDING,
    )
    dependencies = (
        TaskDependency(
            project_id=project.id,
            task_id=target.id,
            prerequisite_task_id=second.id,
            dependency_type=DependencyType.ARTIFACT,
        ),
        TaskDependency(
            project_id=project.id,
            task_id=target.id,
            prerequisite_task_id=first.id,
            dependency_type=DependencyType.COMPLETION,
        ),
    )
    try:
        store.create_project(project)
        store.create_task(first)
        store.create_task(second)
        store.create_task(target, dependencies)
        assert store.get_task_dependencies(target.id) == dependencies
        with database.transaction() as transaction:
            assert store.get_task_dependencies(target.id, transaction=transaction) == dependencies
    finally:
        database.close()


def test_create_is_idempotent_for_same_operation(stores) -> None:
    _, integration_store, project, task = stores
    record = make_integration(project.id, task.id)

    assert integration_store.create(record) == record
    assert integration_store.create(record) == record
    assert integration_store.get(record.id) == record
    assert integration_store.get_by_operation_key(record.operation_key) == record
    assert integration_store.list_by_state(project.id, IntegrationState.PREPARING) == (record,)

    changed = IntegrationRecord(**{
        **record.model_dump(),
        "id": uuid4(),
        "candidate_sha": "9" * 40,
    })
    with pytest.raises(PersistenceError, match="different integration provenance"):
        integration_store.create(changed)


def test_integration_model_rejects_missing_or_inconsistent_evidence(stores) -> None:
    _, _, project, task = stores
    record = make_integration(project.id, task.id)

    with pytest.raises(ValidationError, match="requires trial_sha"):
        IntegrationRecord(**{
            **record.model_dump(),
            "state": IntegrationState.READY,
        })
    with pytest.raises(ValidationError, match="requires verification_ids"):
        IntegrationRecord(**{
            **record.model_dump(),
            "state": IntegrationState.READY,
            "trial_sha": TRIAL_SHA,
        })
    with pytest.raises(ValidationError, match="must equal trial_sha"):
        IntegrationRecord(**{
            **record.model_dump(),
            "state": IntegrationState.PUBLISHED,
            "trial_sha": TRIAL_SHA,
            "published_sha": "4" * 40,
            "verification_ids": (uuid4(),),
        })
    with pytest.raises(ValidationError, match="Extra inputs"):
        IntegrationRecord(**{**record.model_dump(), "unexpected": True})


def test_optimistic_lifecycle_persists_ready_intent_and_publication(stores) -> None:
    _, store, project, task = stores
    preparing = make_integration(project.id, task.id)
    store.create(preparing)

    verifying = IntegrationRecord(**{
        **preparing.model_dump(),
        "state": IntegrationState.VERIFYING,
        "trial_sha": TRIAL_SHA,
        "version": 1,
        "updated_at": NOW + timedelta(seconds=1),
    })
    store.save(verifying, expected_version=0)
    assert store.create(preparing) == verifying
    verification_id = uuid4()
    ready = IntegrationRecord(**{
        **verifying.model_dump(),
        "state": IntegrationState.READY,
        "verification_ids": (verification_id,),
        "version": 2,
        "updated_at": NOW + timedelta(seconds=2),
    })
    store.save(ready, expected_version=1)
    assert store.get(ready.id) == ready

    published = IntegrationRecord(**{
        **ready.model_dump(),
        "state": IntegrationState.PUBLISHED,
        "published_sha": TRIAL_SHA,
        "version": 3,
        "updated_at": NOW + timedelta(seconds=3),
    })
    store.save(published, expected_version=2)
    assert store.get(published.id) == published

    with pytest.raises(ConcurrentUpdateError):
        store.save(published, expected_version=2)


def test_invalid_transition_and_mutated_provenance_are_rejected(stores) -> None:
    _, store, project, task = stores
    preparing = make_integration(project.id, task.id)
    store.create(preparing)

    invalid = IntegrationRecord(**{
        **preparing.model_dump(),
        "state": IntegrationState.READY,
        "trial_sha": TRIAL_SHA,
        "verification_ids": (uuid4(),),
        "version": 1,
        "updated_at": NOW + timedelta(seconds=1),
    })
    with pytest.raises(InvalidTransitionError):
        store.save(invalid, expected_version=0)

    mutated = IntegrationRecord(**{
        **preparing.model_dump(),
        "candidate_sha": "8" * 40,
        "state": IntegrationState.VERIFYING,
        "trial_sha": TRIAL_SHA,
        "version": 1,
        "updated_at": NOW + timedelta(seconds=1),
    })
    with pytest.raises(ValueError, match="provenance"):
        store.save(mutated, expected_version=0)
    assert store.get(preparing.id) == preparing


def test_create_and_transition_honor_caller_transaction(stores) -> None:
    state_store, store, project, task = stores
    record = make_integration(project.id, task.id)
    with pytest.raises(RuntimeError, match="injected crash"):
        with state_store.database.transaction() as transaction:
            store.create(record, transaction=transaction)
            raise RuntimeError("injected crash")
    assert store.get(record.id) is None

    with state_store.database.transaction() as transaction:
        store.create(record, transaction=transaction)
    assert store.get(record.id) == record
