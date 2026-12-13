"""Explicit one-shot supervised repairs; all cloud transports are mocked."""

import hashlib
import json
from uuid import UUID, uuid4

import pytest

from localforge.conductor.guidance import context_items
from localforge.conductor.operations import AttemptCoordinator, next_local_attempt_kind
from localforge.conductor.reducer import AttemptCompletion
from localforge.config import SupervisorSettings
from localforge.domain.attempt import AttemptKind, AttemptStatus, FailureClass
from localforge.domain.execution import PreviousAttemptItem
from localforge.domain.supervisor import EscalationFile
from localforge.domain.task import TaskStatus
from localforge.errors import (
    ContextSourceError,
    ExchangeValidationError,
    PersistenceError,
)
from localforge.observability.events import EventAppender, EventDraft
from localforge.persistence.sqlite import SQLiteStore
from localforge.persistence.store import StateStore
from localforge.scheduler.scheduler import ClaimInput, Scheduler
from tests.m10.test_operational_escalation import (
    _history,
    _review,
    _service,
    _Transport,
    state,
)

__all__ = ["state"]


@pytest.fixture
def guided(state, monkeypatch):
    store, project, task = state
    project = project.model_copy(
        update={
            "supervisor_policy": project.supervisor_policy.model_copy(
                update={"max_guided_repairs_per_task": 1}
            ),
            "version": 1,
        }
    )
    store.save_project(project, expected_version=0)
    task = task.model_copy(
        update={
            "contract": task.contract.model_copy(
                update={"objective": "Fix the production return value"}
            ),
            "version": 1,
        }
    )
    store.save_task(task, (), expected_version=0)
    state = store, project, task
    history = _history(state)
    body = "def value():\n    return 1\n"
    monkeypatch.setattr(
        "localforge.conductor.guidance.packet_evidence",
        lambda *a: (
            (
                EscalationFile(
                    path="src/app.py",
                    sha256=hashlib.sha256(body.encode()).hexdigest(),
                    content=body,
                ),
            ),
            (),
            None,
        ),
    )
    service, transport, _ = _service(
        state, settings=SupervisorSettings(max_guided_repairs_per_task=1)
    )
    service.manager = object()
    return state, history, service, transport


def claim(guided, *, allowed=True):
    (store, project, original), _, _, _ = guided
    task = store.get_task(original.id)
    previous = store.database.fetch_one(
        "SELECT * FROM attempts WHERE task_id=? ORDER BY ordinal DESC LIMIT 1",
        (str(task.id),),
    )
    ticket = ClaimInput(
        "e" * 64,
        store.database.state_root / "guided-attempt",
        uuid4(),
        uuid4(),
        task.base_sha,
        expected_integration_tip=project.integration_tip,
        expected_task_version=task.version,
        expected_previous_attempt_id=None if previous is None else UUID(previous["id"]),
        expected_previous_version=None if previous is None else previous["version"],
    )
    scheduler = Scheduler(
        store,
        session_id=uuid4(),
        claim_inputs={task.id: ticket},
        allow_guided_repairs=allowed,
    )
    return scheduler, scheduler.claim_ready(project.id, 1)


def evidence(previous):
    return (
        PreviousAttemptItem(
            attempt_id=previous.id,
            failure_fingerprint=previous.failure_fingerprint,
            summary='UNTRUSTED PRIOR ATTEMPT EVIDENCE\n{"failure_class":"implementation","detail":"failed"}',
            priority=10,
            token_estimate=0,
        ),
    )


def test_safe_opted_in_decision_authorizes_exactly_one_claim_and_bounded_guidance(
    guided,
):
    (store, project, task), history, service, transport = guided
    outcome = _review(service, project, task)
    assert (
        outcome.called
        and not outcome.operator_review_required
        and outcome.reason == "local_repair_authorized"
    )
    pending = store.get_task(task.id)
    assert pending.status is TaskStatus.PENDING
    assert pending.contract == task.contract and pending.write_scope == task.write_scope
    assert (
        pending.acceptance_criteria == task.acceptance_criteria
        and pending.validation_policy == task.validation_policy
    )
    scheduler, attempts = claim(guided)
    assert len(attempts) == 1 and attempts[0].kind is AttemptKind.SUPERVISOR_REPAIR
    attempt = attempts[0]
    assert store.database.fetch_one(
        "SELECT claimed_attempt_id FROM supervised_repairs"
    )[0] == str(attempt.id)
    items = context_items(
        store, store.get_task(task.id), attempt, evidence(history[-1])
    )
    assert "UNTRUSTED SUPERVISOR REPAIR GUIDANCE" in items[0].summary
    assert "PRIVATE_DIAGNOSIS" in items[0].summary
    assert "PRIVATE" not in outcome.model_dump_json()
    assert not scheduler.claim_ready(project.id, 1)
    coordinator = AttemptCoordinator(store, conductor_session_id=attempt.session_id)
    coordinator.advance(attempt.id, AttemptStatus.RUNNING)
    coordinator.advance(attempt.id, AttemptStatus.VERIFYING)
    current = store.get_task(task.id)
    coordinator.complete(
        AttemptCompletion(
            attempt.session_id, attempt.id, current.version, AttemptStatus.FAILED
        ),
        failure_class=FailureClass.IMPLEMENTATION,
        failure_detail="bounded supervised repair failed",
    )
    assert store.get_task(task.id).status is TaskStatus.BLOCKED
    assert not _review(service, project, store.get_task(task.id)).called
    assert (
        len(transport.calls) == 1
        and store.database.fetch_one("SELECT count(*) FROM attempts")[0] == 4
    )
    assert next_local_attempt_kind((attempt,), FailureClass.ENVIRONMENT) is None


@pytest.mark.parametrize("change", ["scope", "billing", "tip", "disabled"])
def test_stale_or_disabled_authorization_cannot_claim(guided, change):
    (store, project, task), _, service, _ = guided
    assert _review(service, project, task).called
    if change == "scope":
        pending = store.get_task(task.id)
        store.save_task(
            pending.model_copy(
                update={"write_scope": ("other",), "version": pending.version + 1}
            ),
            (),
            expected_version=pending.version,
        )
    elif change == "billing":
        with store.database.transaction() as tx:
            tx.execute("UPDATE model_calls SET billing_state='unknown'")
    elif change == "tip":
        store.save_project(
            project.model_copy(
                update={"integration_tip": "d" * 40, "version": project.version + 1}
            ),
            expected_version=project.version,
        )
    _, attempts = claim(guided, allowed=change != "disabled")
    assert not attempts
    assert (
        store.database.fetch_one("SELECT claimed_attempt_id FROM supervised_repairs")[0]
        is None
    )


def test_atomic_claim_rolls_back_attempt_and_guidance_consumption(guided, monkeypatch):
    (store, project, task), _, service, _ = guided
    _review(service, project, task)

    def fail(*a):
        raise PersistenceError("injected claim crash")

    with monkeypatch.context() as patch:
        patch.setattr("localforge.conductor.guidance.mark_claimed", fail)
        with pytest.raises(PersistenceError):
            claim(guided)
    assert store.database.fetch_one("SELECT count(*) FROM attempts")[0] == 3
    assert (
        store.database.fetch_one("SELECT claimed_attempt_id FROM supervised_repairs")[0]
        is None
    )
    assert store.get_task(task.id).status is TaskStatus.PENDING
    assert len(claim(guided)[1]) == 1


def test_interrupted_guided_attempt_reuses_decision_without_another_call(guided):
    (store, project, task), _, service, transport = guided
    _review(service, project, task)
    _, attempts = claim(guided)
    first = attempts[0]
    coordinator = AttemptCoordinator(store, conductor_session_id=first.session_id)
    coordinator.advance(first.id, AttemptStatus.RUNNING)
    coordinator.stop(first.id, cancelled=False)
    _, attempts = claim(guided)
    assert len(attempts) == 1 and attempts[0].kind is AttemptKind.SUPERVISOR_REPAIR
    assert attempts[0].previous_attempt_id == first.id and len(transport.calls) == 1


def test_changed_decision_is_rejected_before_model_context(guided):
    (store, project, task), history, service, _ = guided
    _review(service, project, task)
    _, attempts = claim(guided)
    row = store.database.fetch_one("SELECT * FROM supervised_repairs")
    (store.database.state_root / row["decision_path"]).write_bytes(b"forged advice")
    with pytest.raises((ContextSourceError, ExchangeValidationError)):
        context_items(
            store, store.get_task(task.id), attempts[0], evidence(history[-1])
        )


@pytest.mark.parametrize(
    "updates",
    [
        {"safety_flags": ["human_approval"]},
        {"allowed_task_ids": []},
        {
            "allowed_acceptance_changes": [
                {"id": "changed", "description": "Weaken checks", "required": False}
            ]
        },
        {"decision_kind": "replan"},
    ],
)
def test_flagged_or_contract_changing_decisions_remain_advisory(guided, updates):
    (store, project, task), _, service, _ = guided

    class UnsafeTransport(_Transport):
        def send(self, *args, **kwargs):
            result = super().send(*args, **kwargs)
            value = json.loads(result.output_text)
            value.update(updates)
            return result.model_copy(update={"output_text": json.dumps(value)})

    transport = UnsafeTransport()
    from localforge.supervisor.codex_subscription import CodexSubscriptionSupervisor

    def factory(**configuration):
        configuration.pop("run_root")
        return CodexSubscriptionSupervisor(transport=transport, **configuration)

    service.supervisor_factory = factory
    outcome = _review(service, project, task)
    assert outcome.called and outcome.operator_review_required
    assert store.get_task(task.id).status is TaskStatus.BLOCKED
    assert store.database.fetch_one("SELECT count(*) FROM supervised_repairs")[0] == 0


def add_check(guided, output, *, wrong_path=False):
    (store, project, task), history, _, _ = guided
    data = output.encode()
    digest = hashlib.sha256(data).hexdigest()
    relative = f"projects/{project.id.hex}/artifacts/{digest[:2]}/{digest}"
    path = store.database.state_root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    EventAppender(store.database).append(
        EventDraft(
            event_id=uuid4(),
            project_id=project.id,
            task_id=task.id,
            attempt_id=history[-1].id,
            entity_type="project",
            entity_id=project.id,
            event_type="verification_completed",
            entity_version=project.version,
            occurred_at=project.updated_at,
            payload={
                "run_id": str(uuid4()),
                "status": "fail",
                "commands": [
                    {
                        "command_id": "pytest",
                        "status": "fail",
                        "stdout": {
                            "relative_path": "outside.txt" if wrong_path else relative,
                            "content_hash": digest,
                        },
                        "stderr": None,
                    }
                ],
            },
            redacted=True,
        )
    )
    return path


def test_distinct_verified_checks_unmask_identical_worker_limit_wrappers(guided):
    (store, project, task), _, service, transport = guided
    with store.database.transaction() as tx:
        tx.execute("UPDATE attempts SET failure_fingerprint=?", ("1" * 64,))
    add_check(
        guided,
        "> assert value('valid') == 1\nE AttributeError: missing method\n"
        + "footer\n" * 100,
    )
    add_check(
        guided,
        "> assert value('valid') == 1\nE ValueError: valid input rejected\n"
        + "footer\n" * 100,
    )
    outcome = _review(service, project, task)
    assert outcome.reason == "local_repair_authorized" and len(transport.calls) == 1


def test_same_check_with_new_run_ids_does_not_trigger_cloud(guided):
    (store, project, task), _, service, transport = guided
    for _ in range(3):
        add_check(
            guided,
            "> assert value('valid') == 1\nE ValueError: valid input rejected\n"
            + str(uuid4())
            + "\n" * 100,
        )
    outcome = _review(service, project, task)
    assert not outcome.called and not transport.calls


@pytest.mark.parametrize("corruption", ["bytes", "path"])
def test_invalid_diagnostic_artifacts_never_construct_cloud_call(guided, corruption):
    (_, project, task), _, service, transport = guided
    path = add_check(
        guided,
        "> assert value() == 1\nE ValueError: broken\n",
        wrong_path=corruption == "path",
    )
    if corruption == "bytes":
        path.write_bytes(b"forged error")
    outcome = _review(service, project, task)
    assert (
        not outcome.called
        and outcome.reason == "supervisor_evidence_invalid"
        and not transport.calls
    )


def test_crash_before_decision_application_replays_without_duplicate_call(
    guided, monkeypatch
):
    (store, project, task), _, service, transport = guided

    def fail(*args, **kwargs):
        raise PersistenceError("injected authorization commit failure")

    with monkeypatch.context() as patch:
        patch.setattr(store, "save_task", fail)
        outcome = _review(service, project, task)
    assert outcome.reason == "decision_application_pending"
    assert store.database.fetch_one("SELECT state FROM escalations")[0] == "resolved"
    assert store.database.fetch_one("SELECT count(*) FROM supervised_repairs")[0] == 0
    assert store.get_task(task.id).status is TaskStatus.BLOCKED
    outcome = _review(service, project, task)
    assert outcome.reason == "local_repair_authorized" and not outcome.called
    assert len(transport.calls) == 1


def test_schema_v2_migrates_without_enabling_existing_projects(state):
    store, project, task = state
    previous = store.database.fetch_one("SELECT supervisor_policy_json FROM projects")[
        0
    ]
    policy = json.loads(previous)
    policy.pop("max_guided_repairs_per_task")
    legacy = json.dumps(policy)
    with store.database.transaction() as tx:
        tx.execute("DROP TABLE supervised_repairs")
        tx.execute("DELETE FROM schema_migrations WHERE version=3")
        tx.execute("PRAGMA user_version=2")
        tx.execute("UPDATE projects SET supervisor_policy_json=?", (legacy,))
    migrated = SQLiteStore(store.database.state_root)
    try:
        assert migrated.pragma_snapshot()["user_version"] == 3
        assert (
            StateStore(migrated)
            .get_project(project.id)
            .supervisor_policy.max_guided_repairs_per_task
            == 0
        )
        assert (
            migrated.fetch_one("SELECT supervisor_policy_json FROM projects")[0]
            == legacy
        )
        assert StateStore(migrated).get_task(task.id) == task
        assert migrated.fetch_one("SELECT count(*) FROM supervised_repairs")[0] == 0
    finally:
        migrated.close()


def test_billing_changed_after_claim_blocks_guidance_delivery(guided):
    (store, project, task), history, service, _ = guided
    _review(service, project, task)
    _, attempts = claim(guided)
    with store.database.transaction() as tx:
        tx.execute("UPDATE model_calls SET billing_state='unknown'")
    with pytest.raises(ContextSourceError, match="billing"):
        context_items(
            store, store.get_task(task.id), attempts[0], evidence(history[-1])
        )


def test_zero_runtime_cap_preserves_metadata_only_advisory_behavior(
    guided, monkeypatch
):
    (store, project, task), _, service, transport = guided
    service.settings = SupervisorSettings(max_guided_repairs_per_task=0)

    def forbidden(*args):
        raise AssertionError(
            "default mode must not read repair source for transmission"
        )

    monkeypatch.setattr("localforge.conductor.guidance.packet_evidence", forbidden)
    outcome = _review(service, project, task)
    assert outcome.called and outcome.operator_review_required
    assert transport.calls[0].affected_files == ()
    assert store.database.fetch_one("SELECT count(*) FROM supervised_repairs")[0] == 0


def test_competing_claims_cannot_consume_one_authorization_twice(guided):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    (store, project, task), history, service, _ = guided
    _review(service, project, task)
    pending = store.get_task(task.id)
    barrier = Barrier(2)

    def compete():
        ticket = ClaimInput(
            "e" * 64,
            store.database.state_root / str(uuid4()),
            uuid4(),
            uuid4(),
            pending.base_sha,
            expected_integration_tip=project.integration_tip,
            expected_task_version=pending.version,
            expected_previous_attempt_id=history[-1].id,
            expected_previous_version=history[-1].version,
        )
        scheduler = Scheduler(
            store,
            session_id=uuid4(),
            claim_inputs={task.id: ticket},
            allow_guided_repairs=True,
        )
        barrier.wait(timeout=5)
        return scheduler.claim_ready(project.id, 1)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: compete(), range(2)))
    claimed = [attempt for result in results for attempt in result]
    assert len(claimed) == 1
    assert store.database.fetch_one(
        "SELECT claimed_attempt_id FROM supervised_repairs"
    )[0] == str(claimed[0].id)
    assert store.database.fetch_one("SELECT count(*) FROM attempts")[0] == 4
