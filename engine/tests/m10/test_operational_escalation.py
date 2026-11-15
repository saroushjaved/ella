"""Exception-only production escalation, using mocked subscription transports."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from localforge.conductor.escalation import ExceptionalEscalation
from localforge.conductor.recovery_records import read_record
from localforge.config import SupervisorSettings
from localforge.context.budget import estimate_json_tokens
from localforge.domain.attempt import Attempt, AttemptKind, AttemptStatus, FailureClass
from localforge.domain.events import BillingState
from localforge.domain.project import (
    Project,
    ProjectProfile,
    ProjectStatus,
    SupervisorPolicySnapshot,
)
from localforge.domain.supervisor import (
    EscalationPacket,
    SupervisorDecision,
    SupervisorDecisionKind,
)
from localforge.domain.task import (
    AcceptanceCriterion,
    Task,
    TaskContract,
    TaskKind,
    TaskStatus,
    ValidationPolicy,
)
from localforge.models.protocol import CancellationToken
from localforge.persistence.sqlite import SQLiteStore
from localforge.persistence.store import ModelCallRecord, StateStore
from localforge.supervisor.codex_subscription import (
    CodexExecResult,
    CodexSubscriptionSupervisor,
)
from localforge.supervisor.protocol import SupervisorUsage

NOW = datetime(2026, 10, 1, tzinfo=UTC)
REVISION = "a" * 40
TREE = "c" * 40


@pytest.fixture
def state(tmp_path):
    database = SQLiteStore(tmp_path / "state")
    store = StateStore(database, clock=lambda: NOW)
    project = Project(id=uuid4(), objective="Repair token=PRIVATE_OBJECTIVE",
        repository_path=str(tmp_path / "repository"), profile=ProjectProfile.PYTHON_CLI,
        initial_sha=REVISION, integration_ref="refs/localforge/integration", integration_tip=REVISION,
        plan_version=2, architecture_hash="b" * 64, policy_snapshot={},
        supervisor_policy=SupervisorPolicySnapshot(enabled=True, automatic=True,
            max_calls_per_project=6, max_input_tokens_per_call=20_000,
            max_output_tokens_per_call=3000, max_project_cost_usd=3.0),
        status=ProjectStatus.RUNNING, version=0, created_at=NOW, updated_at=NOW)
    store.create_project(project)
    task = Task(id=uuid4(), project_id=project.id, kind=TaskKind.IMPLEMENTATION,
        description="Fix implementation secret=PRIVATE_DESCRIPTION", priority=1,
        contract=TaskContract(objective="Fix password=PRIVATE_CONTRACT", expected_output="Checks pass"),
        acceptance_criteria=(AcceptanceCriterion(id="tests", description="Tests pass"),),
        write_scope=("src",), validation_policy=ValidationPolicy(required_command_ids=("pytest",)),
        base_sha=REVISION, status=TaskStatus.BLOCKED, version=0)
    store.create_task(task)
    yield store, project, task
    database.close()


def _history(state, *, fingerprints=None, classes=None, kinds=None):
    store, _, task = state
    fingerprints = fingerprints or ("1" * 64, "2" * 64, "3" * 64)
    classes = classes or (FailureClass.IMPLEMENTATION,) * len(fingerprints)
    kinds = kinds or (AttemptKind.INITIAL, AttemptKind.LOCAL_REPAIR, AttemptKind.REVIEW_REPAIR)
    previous = None
    history = []
    for ordinal, (fingerprint, failure_class, kind) in enumerate(zip(fingerprints, classes, kinds, strict=True), 1):
        attempt = Attempt(id=uuid4(), task_id=task.id, ordinal=ordinal, kind=kind,
            previous_attempt_id=previous, base_sha=REVISION, input_manifest_hash="e" * 64,
            workspace_path=str(store.database.state_root / f"attempt-{ordinal}"), session_id=uuid4(),
            status=AttemptStatus.FAILED, failure_class=failure_class, failure_fingerprint=fingerprint,
            version=0, created_at=NOW, started_at=NOW, finished_at=NOW)
        store.create_attempt(attempt)
        previous = attempt.id
        history.append(attempt)
    return tuple(history)


class _Transport:
    def __init__(self, *, error=None, decision_kind=SupervisorDecisionKind.LOCAL_REPAIR):
        self.error, self.kind = error, decision_kind
        self.calls = []
        self.preflights = 0

    def validate_available(self):
        self.preflights += 1

    def send(self, prompt, schema, *, model, timeout_seconds):
        packet = EscalationPacket.model_validate_json(prompt.split("<escalation_packet>\n")[1].split("\n</escalation_packet>")[0])
        self.calls.append(packet)
        if self.error:
            raise self.error
        decision = SupervisorDecision(decision_id=uuid4(), packet_id=packet.packet_id,
            source_revision=packet.source_tree_sha, decision_kind=self.kind,
            diagnosis="PRIVATE_DIAGNOSIS stays in protected artifact", allowed_task_ids=(packet.task_id,),
            confidence=0.8, response_id="mock-response")
        return CodexExecResult(thread_id="mock-response", output_text=decision.model_dump_json(),
            usage=SupervisorUsage(input_tokens=1000, output_tokens=100))


def _service(state, *, transport=None, settings=None):
    store, _, _ = state
    transport = transport or _Transport()
    constructions = []

    def factory(**configuration):
        constructions.append(configuration)
        configuration.pop("run_root")
        return CodexSubscriptionSupervisor(transport=transport, **configuration)

    service = ExceptionalEscalation(store=store, state_root=store.database.state_root,
        settings=settings or SupervisorSettings(), supervisor_factory=factory)
    return service, transport, constructions


def _review(service, project, task, *, cancel=None, tree=TREE):
    return asyncio.run(service.review_blocked(project, (task,),
        cancel=cancel or CancellationToken(), source_tree_sha=tree))


@pytest.mark.parametrize("condition", ["disabled", "automatic", "running", "cancelled", "settings_automatic"])
def test_policy_and_cancellation_gates_never_construct_provider(state, condition):
    store, project, task = state
    _history(state)
    updates = {}
    settings = SupervisorSettings()
    cancel = CancellationToken()
    if condition in {"disabled", "automatic"}:
        updates["supervisor_policy"] = project.supervisor_policy.model_copy(update={
            "enabled" if condition == "disabled" else "automatic": False})
    if condition == "running":
        updates["status"] = ProjectStatus.PAUSED
    if condition == "cancelled":
        cancel.cancel()
    if condition == "settings_automatic":
        settings = settings.model_copy(update={"automatic": False})
    if updates:
        project = project.model_copy(update={**updates, "version": 1})
        store.save_project(project, expected_version=0)
    service, transport, constructions = _service(state, settings=settings)
    outcome = _review(service, project, task, cancel=cancel)
    assert not outcome.called and constructions == [] and transport.calls == []
    assert store.database.fetch_one("SELECT COUNT(*) FROM escalations")[0] == 0


@pytest.mark.parametrize("scenario", ["ordinary", "same_fingerprint", "unreviewed", "environment", "protocol", "timeout"])
def test_ordinary_unreviewed_and_infrastructure_failures_stay_local(state, scenario):
    store, project, task = state
    if scenario == "same_fingerprint":
        _history(state, fingerprints=("1" * 64,) * 3)
    elif scenario == "unreviewed":
        _history(state, fingerprints=("1" * 64, "2" * 64),
            kinds=(AttemptKind.INITIAL, AttemptKind.LOCAL_REPAIR))
    elif scenario in {"environment", "protocol", "timeout"}:
        _history(state, classes=(FailureClass(scenario),) * 3)
    else:
        _history(state)
        task = task.model_copy(update={"status": TaskStatus.PENDING, "version": 1})
        store.save_task(task, (), expected_version=0)
    service, transport, constructions = _service(state)
    outcome = _review(service, project, task)
    assert not outcome.called and outcome.reason == "local_recovery_not_exhausted"
    assert not constructions and not transport.calls


def test_eligible_mocked_subscription_review_is_bound_durable_and_advisory(state):
    store, project, task = state
    history = _history(state)
    service, transport, constructions = _service(state)
    outcome = _review(service, project, task)
    assert outcome.called and outcome.operator_review_required
    assert outcome.decision_kind is SupervisorDecisionKind.LOCAL_REPAIR
    assert len(transport.calls) == 1
    packet = transport.calls[0]
    assert packet.source_tree_sha == TREE and packet.bounded_context.source_revision == REVISION
    assert packet.attempts[-1].attempt_id == history[-1].id
    assert packet.diff == "" and packet.affected_files == () and packet.reviewer_diagnosis is None
    assert all(failure.bounded_output == "" for failure in packet.failures)
    assert "PRIVATE" not in packet.model_dump_json()
    assert estimate_json_tokens(packet.model_dump(mode="json")) <= 8000
    assert outcome.artifact.byte_length > 0
    decision = read_record(store.database.state_root / outcome.artifact.relative_path,
        "supervisor_decision", SupervisorDecision, state_root=store.database.state_root)
    assert decision.diagnosis.startswith("PRIVATE_DIAGNOSIS")
    assert "PRIVATE" not in outcome.model_dump_json()
    assert store.get_task(task.id) == task
    assert store.get_project(project.id) == project
    call = store.database.fetch_one("SELECT * FROM model_calls")
    assert call["billing_state"] == "settled" and call["provider"] == "chatgpt"
    assert call["reserved_cost_microusd"] == 0 and call["attempt_id"] == str(history[-1].id)
    event = store.database.fetch_one("SELECT * FROM events WHERE event_type='supervisor_decision'")
    assert event["redacted"] == 1 and "PRIVATE" not in event["payload_json"]
    assert constructions[0]["governor"].caps.max_input_tokens_per_call == 20_000
    repeated = _review(service, project, task)
    assert not repeated.called and repeated.artifact == outcome.artifact
    assert repeated.reason == "decision_already_recorded" and len(transport.calls) == 1
    fresh_service, _, other_constructions = _service(state)
    assert not _review(fresh_service, project, task).called
    assert other_constructions == []


def test_lost_response_marks_unknown_and_restart_never_resends(state):
    store, project, task = state
    _history(state)
    service, transport, _ = _service(state, transport=_Transport(error=TimeoutError("PRIVATE")))
    outcome = _review(service, project, task)
    assert outcome.called and outcome.reason == "unknown_billing_outcome"
    assert store.database.fetch_one("SELECT billing_state FROM model_calls")[0] == "unknown"
    assert store.database.fetch_one("SELECT state FROM escalations")[0] == "unknown"
    second, other_transport, constructions = _service(state)
    assert _review(second, project, task).reason == "prior_supervisor_outcome_fenced"
    assert len(transport.calls) == 1 and not other_transport.calls and not constructions


def test_existing_unknown_ledger_fences_different_request_before_factory(state):
    store, project, task = state
    _history(state)
    store.create_model_call(ModelCallRecord(id=uuid4(), project_id=project.id, task_id=task.id,
        role="supervisor", provider="chatgpt", model="gpt-6-astra", request_key="older-unknown",
        reserved_input_tokens=20_000, reserved_output_tokens=3000, reserved_cost_microusd=0,
        price_snapshot={}, billing_state=BillingState.UNKNOWN, version=0, created_at=NOW, updated_at=NOW))
    service, transport, constructions = _service(state)
    assert _review(service, project, task).reason == "unknown_billing_outcome"
    assert not constructions and not transport.calls


@pytest.mark.parametrize("condition", ["zero_calls", "small_input", "min_caps"])
def test_accepted_project_caps_are_never_exceeded(state, condition):
    store, project, task = state
    _history(state)
    updates = {"max_calls_per_project": 2, "max_output_tokens_per_call": 1000,
               "max_input_tokens_per_call": 19_000, "max_project_cost_usd": 1.0}
    if condition == "zero_calls":
        updates["max_calls_per_project"] = 0
    if condition == "small_input":
        updates["max_input_tokens_per_call"] = 10_000
    project = project.model_copy(update={"supervisor_policy": project.supervisor_policy.model_copy(update=updates),
                                          "version": 1})
    store.save_project(project, expected_version=0)
    service, transport, constructions = _service(state)
    outcome = _review(service, project, task)
    if condition != "min_caps":
        assert not outcome.called and not constructions and not transport.calls
    else:
        caps = constructions[0]["governor"].caps
        assert (caps.max_calls_per_project, caps.max_input_tokens_per_call,
                caps.max_output_tokens_per_call, caps.max_project_cost_microusd) == (2, 19000, 1000, 1_000_000)


def test_default_responses_provider_is_explicitly_unsupported_without_injected_credentials(state):
    store, project, task = state
    _history(state)
    service = ExceptionalEscalation(store=store, state_root=store.database.state_root,
        settings=SupervisorSettings(provider="responses"))
    assert _review(service, project, task).reason == "supervisor_provider_unsupported"
    assert store.database.fetch_one("SELECT COUNT(*) FROM model_calls")[0] == 0
