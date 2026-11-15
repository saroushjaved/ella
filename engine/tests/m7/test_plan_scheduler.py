from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

from localforge.conductor.operations import (
    AttemptCoordinator,
    CompletionDisposition,
    next_local_attempt_kind,
)
from localforge.conductor.reducer import AttemptCompletion, PlanCompiler
from localforge.domain.attempt import AttemptKind, AttemptStatus, FailureClass
from localforge.domain.project import (
    Project,
    ProjectProfile,
    ProjectStatus,
    SupervisorPolicySnapshot,
)
from localforge.domain.task import TaskStatus
from localforge.models.protocol import PlanAction, PlanTaskDraft
from localforge.persistence.sqlite import SQLiteStore
from localforge.persistence.store import StateStore
from localforge.scheduler import ClaimInput, Scheduler, derive_ready

NOW = datetime(2026, 9, 23, tzinfo=UTC)


def _project(tmp_path: Path) -> Project:
    return Project(
        id=uuid4(), objective="Create one Python file", repository_path=str(tmp_path),
        profile=ProjectProfile.PYTHON_CLI, initial_sha="a" * 40,
        integration_ref="refs/localforge/integration", integration_tip="a" * 40,
        plan_version=1, architecture_hash="b" * 64, policy_snapshot={},
        supervisor_policy=SupervisorPolicySnapshot(
            enabled=False, automatic=False, max_calls_per_project=0,
            max_input_tokens_per_call=1000, max_output_tokens_per_call=100,
            max_project_cost_usd=0,
        ),
        status=ProjectStatus.READY, version=0, created_at=NOW, updated_at=NOW,
    )


def _draft(key: str, scope: str, *, deps=(), priority=0) -> PlanTaskDraft:
    return PlanTaskDraft(
        key=key, title=key, description=f"Implement {key}",
        dependency_keys=deps, write_scope=(scope,),
        required_check_ids=("pytest",), priority=priority,
    )


def _compiled(project: Project, *drafts: PlanTaskDraft):
    return PlanCompiler().compile(
        project, PlanAction(summary="small plan", tasks=drafts),
        allowed_check_ids=("pytest",),
    )


def test_plan_compiler_checks_profile_priority_and_dag(tmp_path: Path) -> None:
    project = _project(tmp_path)
    compiled = _compiled(project, _draft("base", "src/base.py"),
                         _draft("dependent", "src/next.py", deps=("base",)))
    assert compiled.tasks[1].dependency_ids == (compiled.tasks[0].id,)
    assert compiled.dependencies[0].prerequisite_task_id == compiled.tasks[0].id
    with pytest.raises(ValueError, match="negative task priority"):
        _compiled(project, _draft("bad", "src/bad.py", priority=-1))
    with pytest.raises(ValueError, match="outside the protected profile"):
        PlanCompiler().compile(
            project, PlanAction(summary="bad", tasks=(_draft("x", "src/x.py"),)),
            allowed_check_ids=("ruff",),
        )
    with pytest.raises(ValueError, match="cycle"):
        PlanAction(summary="cycle", tasks=(
            _draft("a", "a.py", deps=("b",)),
            _draft("b", "b.py", deps=("a",)),
        ))


def test_ready_claims_are_atomic_ordered_and_scope_fenced(tmp_path: Path) -> None:
    database = SQLiteStore(tmp_path / "state")
    try:
        store = StateStore(database)
        project = _project(tmp_path / "repo")
        store.create_project(project)
        compiled = _compiled(
            project,
            _draft("low", "src/shared.py", priority=1),
            _draft("high", "src/shared.py", priority=5),
            _draft("parallel", "tests/test_other.py", priority=3),
            _draft("dependent", "src/dependent.py", deps=("high",), priority=10),
        )
        for task in compiled.tasks:
            store.create_task(task, tuple(
                dependency for dependency in compiled.dependencies if dependency.task_id == task.id
            ))
        assert {task.description for task in derive_ready(compiled.tasks)} == {
            "Implement low", "Implement high", "Implement parallel",
        }

        def claim_input() -> ClaimInput:
            attempt_id = uuid4()
            return ClaimInput(
                input_manifest_hash="c" * 64,
                workspace_path=tmp_path / "worktrees" / attempt_id.hex,
                attempt_id=attempt_id, operation_id=uuid4(), source_revision="a" * 40,
            )

        session_id = uuid4()
        scheduler = Scheduler(store, session_id=session_id, claim_inputs={
            task.id: claim_input() for task in compiled.tasks
        })
        claims = scheduler.claim_ready(project.id, 2)
        assert len(claims) == 2
        assert [store.get_task(item.task_id).description for item in claims] == [
            "Implement high", "Implement parallel",
        ]
        assert scheduler.claim_ready(project.id, 2) == ()
        assert store.get_task(compiled.tasks[0].id).status is TaskStatus.PENDING
        assert store.get_task(compiled.tasks[3].id).status is TaskStatus.PENDING
        assert all(store.get_task(item.task_id).active_attempt_id == item.id for item in claims)
        assert store.get_project(project.id).status is ProjectStatus.RUNNING
    finally:
        database.close()


def test_competing_claims_do_not_duplicate_attempt(tmp_path: Path) -> None:
    database = SQLiteStore(tmp_path / "state")
    try:
        store = StateStore(database)
        project = _project(tmp_path / "repo")
        store.create_project(project)
        task = _compiled(project, _draft("one", "src/one.py")).tasks[0]
        store.create_task(task)

        def ticket() -> ClaimInput:
            identity = uuid4()
            return ClaimInput("c" * 64, tmp_path / identity.hex, identity, uuid4(), "a" * 40)

        first = Scheduler(store, session_id=uuid4(), claim_inputs={task.id: ticket()})
        second = Scheduler(store, session_id=uuid4(), claim_inputs={task.id: ticket()})
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = tuple(pool.map(lambda scheduler: scheduler.claim_ready(project.id, 1),
                                      (first, second)))
        assert sorted(len(outcome) for outcome in outcomes) == [0, 1]
        assert database.fetch_one("SELECT COUNT(*) AS n FROM attempts")["n"] == 1
    finally:
        database.close()


def test_completion_session_and_version_fences(tmp_path: Path) -> None:
    database = SQLiteStore(tmp_path / "state")
    try:
        store = StateStore(database)
        project = _project(tmp_path / "repo")
        store.create_project(project)
        task = _compiled(project, _draft("one", "src/one.py")).tasks[0]
        store.create_task(task)
        session_id = uuid4()
        scheduler = Scheduler(
            store, session_id=session_id,
            claim_inputs={task.id: ClaimInput("c" * 64, tmp_path / "workspace", uuid4(), uuid4(), "a" * 40)},
        )
        attempt = scheduler.claim_ready(project.id, 1)[0]
        coordinator = AttemptCoordinator(store, conductor_session_id=session_id)
        coordinator.advance(attempt.id, AttemptStatus.RUNNING)
        coordinator.advance(attempt.id, AttemptStatus.VERIFYING)
        version = store.get_task(task.id).version
        completion = AttemptCompletion(session_id, attempt.id, version, AttemptStatus.PASSED)
        assert coordinator.complete(
            AttemptCompletion(uuid4(), attempt.id, version, AttemptStatus.PASSED),
            candidate_sha="d" * 40, candidate_ref="refs/localforge/candidates/one",
        ).disposition is CompletionDisposition.IGNORED
        assert coordinator.complete(
            AttemptCompletion(session_id, attempt.id, version - 1, AttemptStatus.PASSED),
            candidate_sha="d" * 40, candidate_ref="refs/localforge/candidates/one",
        ).disposition is CompletionDisposition.IGNORED
        assert coordinator.complete(
            completion, candidate_sha="d" * 40,
            candidate_ref="refs/localforge/candidates/one",
        ).disposition is CompletionDisposition.ACCEPTED
        assert store.get_task(task.id).status is TaskStatus.CANDIDATE
        assert coordinator.complete(
            completion, candidate_sha="d" * 40,
            candidate_ref="refs/localforge/candidates/one",
        ).disposition is CompletionDisposition.IGNORED
    finally:
        database.close()


def test_local_retry_ladder_is_bounded() -> None:
    assert next_local_attempt_kind((), FailureClass.POLICY) is None
    assert next_local_attempt_kind((), FailureClass.VERIFICATION) is AttemptKind.LOCAL_REPAIR
    assert next_local_attempt_kind((), FailureClass.TIMEOUT) is None
    assert next_local_attempt_kind((), FailureClass.TIMEOUT, flaky_retry_allowed=True) is AttemptKind.LOCAL_REPAIR


def test_claim_rejects_stale_prepared_revision(tmp_path: Path) -> None:
    database = SQLiteStore(tmp_path / "state")
    try:
        store = StateStore(database)
        project = _project(tmp_path / "repo")
        store.create_project(project)
        task = _compiled(project, _draft("one", "src/one.py")).tasks[0]
        store.create_task(task)
        stale = ClaimInput("c" * 64, tmp_path / "workspace", uuid4(), uuid4(), "b" * 40)
        scheduler = Scheduler(store, session_id=uuid4(), claim_inputs={task.id: stale})
        assert scheduler.claim_ready(project.id, 1) == ()
        assert store.get_task(task.id).status is TaskStatus.PENDING
    finally:
        database.close()


def test_repair_ladder_claims_once_each_then_blocks(tmp_path: Path) -> None:
    database = SQLiteStore(tmp_path / "state")
    try:
        store = StateStore(database)
        project = _project(tmp_path / "repo")
        store.create_project(project)
        task = _compiled(project, _draft("one", "src/one.py")).tasks[0]
        store.create_task(task)
        session_id = uuid4()
        coordinator = AttemptCoordinator(store, conductor_session_id=session_id)
        observed = []
        for expected_kind in (
            AttemptKind.INITIAL, AttemptKind.LOCAL_REPAIR, AttemptKind.REVIEW_REPAIR,
        ):
            claim = ClaimInput("c" * 64, tmp_path / uuid4().hex, uuid4(), uuid4(), "a" * 40)
            scheduler = Scheduler(
                store, session_id=session_id, claim_inputs={task.id: claim},
            )
            attempt = scheduler.claim_ready(project.id, 1)[0]
            observed.append(attempt.kind)
            assert attempt.kind is expected_kind
            coordinator.advance(attempt.id, AttemptStatus.RUNNING)
            coordinator.advance(attempt.id, AttemptStatus.VERIFYING)
            version = store.get_task(task.id).version
            assert coordinator.complete(
                AttemptCompletion(session_id, attempt.id, version, AttemptStatus.FAILED),
                failure_class=FailureClass.VERIFICATION,
                failure_detail="protected pytest check failed",
            ).disposition is CompletionDisposition.ACCEPTED
        assert store.get_task(task.id).status is TaskStatus.BLOCKED
        assert scheduler.claim_ready(project.id, 1) == ()
        assert observed == [
            AttemptKind.INITIAL, AttemptKind.LOCAL_REPAIR, AttemptKind.REVIEW_REPAIR,
        ]
    finally:
        database.close()


def test_pause_and_cancel_fence_attempt_completion(tmp_path: Path) -> None:
    database = SQLiteStore(tmp_path / "state")
    try:
        store = StateStore(database)
        project = _project(tmp_path / "repo")
        store.create_project(project)
        task = _compiled(project, _draft("one", "src/one.py")).tasks[0]
        store.create_task(task)
        session_id = uuid4()
        scheduler = Scheduler(
            store, session_id=session_id,
            claim_inputs={task.id: ClaimInput(
                "c" * 64, tmp_path / "workspace", uuid4(), uuid4(), "a" * 40,
            )},
        )
        attempt = scheduler.claim_ready(project.id, 1)[0]
        coordinator = AttemptCoordinator(store, conductor_session_id=session_id)
        coordinator.advance(attempt.id, AttemptStatus.RUNNING)
        version = store.get_task(task.id).version
        outcome = coordinator.stop(attempt.id, cancelled=False)
        assert outcome.disposition is CompletionDisposition.ACCEPTED
        assert store.get_task(task.id).status is TaskStatus.PENDING
        assert store.get_attempt(attempt.id).status is AttemptStatus.INTERRUPTED
        stale = AttemptCompletion(session_id, attempt.id, version, AttemptStatus.PASSED)
        assert coordinator.complete(
            stale, candidate_sha="d" * 40,
            candidate_ref="refs/localforge/candidates/one",
        ).disposition is CompletionDisposition.IGNORED
        replacement = Scheduler(
            store, session_id=session_id,
            claim_inputs={task.id: ClaimInput(
                "c" * 64, tmp_path / "workspace2", uuid4(), uuid4(), "a" * 40,
            )},
        ).claim_ready(project.id, 1)[0]
        coordinator.advance(replacement.id, AttemptStatus.RUNNING)
        assert coordinator.stop(replacement.id, cancelled=True).disposition is CompletionDisposition.ACCEPTED
        assert store.get_task(task.id).status is TaskStatus.CANCELLED
    finally:
        database.close()
