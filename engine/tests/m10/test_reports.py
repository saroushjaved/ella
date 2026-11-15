from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from localforge.conductor.ipc import ControlResponse
from localforge.domain.attempt import Attempt, AttemptKind, AttemptStatus
from localforge.domain.events import BillingState
from localforge.domain.project import (
    Project,
    ProjectProfile,
    ProjectStatus,
    SupervisorPolicySnapshot,
)
from localforge.domain.task import (
    AcceptanceCriterion,
    Task,
    TaskContract,
    TaskDependency,
    TaskKind,
    TaskStatus,
    ValidationPolicy,
)
from localforge.errors import ExchangeValidationError, PersistenceError
from localforge.observability.events import EventAppender, EventDraft
from localforge.observability.reports import (
    DETAIL_LIMIT,
    MAX_REPORT_BYTES,
    ProjectReport,
    ReportService,
    StateCounts,
    render_summary,
)
from localforge.persistence.sqlite import SQLiteStore
from localforge.persistence.store import ModelCallRecord, StateStore
from localforge.serialization import canonical_json_bytes

NOW = datetime(2026, 10, 1, tzinfo=UTC)
SHA = "a" * 40
HASH = "b" * 64


@pytest.fixture
def state(tmp_path):
    database = SQLiteStore(tmp_path / "state")
    store = StateStore(database, clock=lambda: NOW)
    project = Project(
        id=uuid4(), objective="token=PRIVATE_OBJECTIVE", repository_path=str(tmp_path),
        profile=ProjectProfile.PYTHON_CLI, initial_sha=SHA,
        integration_ref="refs/localforge/integration", integration_tip=SHA,
        plan_version=1, architecture_hash=HASH, policy_snapshot={"password": "PRIVATE_CONFIG"},
        supervisor_policy=SupervisorPolicySnapshot(
            enabled=True, automatic=True, max_calls_per_project=6, max_input_tokens_per_call=20_000,
            max_output_tokens_per_call=3_000, max_project_cost_usd=3.0,
        ), status=ProjectStatus.READY, version=0, created_at=NOW, updated_at=NOW,
    )
    store.create_project(project)
    task = Task(
        id=uuid4(), project_id=project.id, kind=TaskKind.IMPLEMENTATION,
        description="secret=PRIVATE_TASK", priority=1,
        contract=TaskContract(objective="test", expected_output="passing tests"),
        acceptance_criteria=(AcceptanceCriterion(id="tests", description="tests pass"),),
        write_scope=("src",), validation_policy=ValidationPolicy(required_command_ids=("pytest",)),
        base_sha=SHA, status=TaskStatus.PENDING, version=0,
    )
    store.create_task(task)
    yield store, project, task, ReportService(store, database.state_root)
    database.close()


def _attempt(store, task, *, kind=AttemptKind.INITIAL):
    attempt = Attempt(
        id=uuid4(), task_id=task.id, ordinal=1, kind=kind, base_sha=SHA,
        input_manifest_hash=HASH, workspace_path=str(store.database.state_root / "attempt"),
        session_id=uuid4(), status=AttemptStatus.PREPARING, created_at=NOW,
    )
    store.create_attempt(attempt)
    return attempt


def _event(store, project, event_type, *, attempt=None, **payload):
    return EventAppender(store.database).append(EventDraft(
        event_id=uuid4(), project_id=project.id, entity_type="project", entity_id=project.id,
        task_id=attempt.task_id if attempt else None, attempt_id=attempt.id if attempt else None,
        event_type=event_type, entity_version=0, occurred_at=NOW, payload=payload,
    ))


def test_read_only_snapshot_schema_and_unavailable_metrics(state):
    store, project, _, reports = state
    before = store.database._writer.total_changes
    report = reports.status(project.id)
    assert store.database._writer.total_changes == before
    assert report.tasks.total == 1 and report.tasks.by_state == {"pending": 1}
    assert report.local_usage.input_tokens is None
    assert report.local_usage.settled_cost_microusd is None
    assert not report.local_usage.cost_complete
    assert report.autonomy.canonical_task_count is None
    assert report.sandbox.state == "unavailable"
    assert "unavailable" in render_summary(report)
    assert ProjectReport.model_validate_json(canonical_json_bytes(report)) == report
    with pytest.raises(ValidationError):
        ProjectReport.model_validate_json(canonical_json_bytes(report)[:-1] + b',"unexpected":true}')
    with pytest.raises(ValidationError):
        report.project_version = 1
    with pytest.raises(ValidationError):
        StateCounts(total=1, by_state={"active": -1})


def test_missing_project_and_unowned_report_root_refused(state, tmp_path):
    store, _, _, reports = state
    with pytest.raises(PersistenceError, match="project does not exist"):
        reports.status(uuid4())
    with pytest.raises(PersistenceError, match="owned state root"):
        ReportService(store, tmp_path / "elsewhere")


def test_active_tasks_dependency_blockers_events_and_redaction(state):
    store, project, task, reports = state
    attempt = _attempt(store, task)
    active = task.model_copy(update={
        "status": TaskStatus.ACTIVE, "active_attempt_id": attempt.id,
        "next_action": "Review api_key=PRIVATE_NEXT and Bearer PRIVATE_BEARER\x1b[31m", "version": 1,
    })
    store.save_task(active, (), expected_version=0)
    dependent = task.model_copy(update={"id": uuid4(), "dependency_ids": (task.id,)})
    store.create_task(dependent, (TaskDependency(
        project_id=project.id, task_id=dependent.id, prerequisite_task_id=task.id,
    ),))
    _event(store, project, "crash_reconciled", secret="PRIVATE_EVENT", prompt="PRIVATE_PROMPT")
    _event(store, project, "sandbox_stopped", output="PRIVATE_OUTPUT")
    report = reports.status(project.id)
    assert report.active_tasks[0].active_attempt_id == attempt.id
    assert report.active_attempts[0].attempt_id == attempt.id
    assert report.dependency_blockers[0].prerequisite_id == task.id
    assert report.last_recovery_event.event_type == "crash_reconciled"
    assert report.sandbox.state == "sandbox_stopped"
    data = canonical_json_bytes(report)
    assert b"PRIVATE" not in data
    assert report.active_tasks[0].next_action == "Local worker or verification is running"
    assert b"\\u001b" not in data


def test_verification_integration_failures_and_commit_summary(state):
    store, project, task, reports = state
    attempt = _attempt(store, task)
    run, integration = uuid4(), uuid4()
    with store.database.transaction() as tx:
        tx.execute(
            "INSERT INTO integrations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (str(integration), str(project.id), str(task.id), SHA, SHA, None, None,
             "integration-key", "rejected", "[]", 0, NOW.isoformat(), NOW.isoformat()),
        )
        tx.execute(
            "INSERT INTO verification_runs VALUES (?,?,?,?,?,?,?,?,?,?)",
            (str(run), str(attempt.id), str(integration), SHA, HASH, HASH, "fail",
             json.dumps([{"command_id": "pytest", "status": "fail", "log": "PRIVATE_LOG",
                          "stdout": {"relative_path": f"projects/{project.id.hex}/artifacts/{HASH[:2]}/{HASH}", "sha256": HASH}}]),
             "[]", NOW.isoformat()),
        )
    report = reports.status(project.id)
    assert report.verification.by_state == {"fail": 1}
    assert report.verification_failures[0].run_id == run
    assert report.integration_history[0].candidate_sha == SHA
    assert report.integrations.by_state == {"rejected": 1}
    assert report.verification_results[0].commands[0].stdout.content_hash == HASH
    assert b"PRIVATE_LOG" not in canonical_json_bytes(report)


def test_known_and_unknown_usage_are_kept_separate(state):
    store, project, task, reports = state
    for role, usage in [
        ("worker", {"input_tokens": 20, "output_tokens": 5, "cached_tokens": 0}),
        ("supervisor", {"input_tokens": 40, "output_tokens": 10, "cached_input_tokens": 5}),
        ("supervisor", None),
    ]:
        store.create_model_call(ModelCallRecord(
            id=uuid4(), project_id=project.id, task_id=task.id, role=role,
            provider="fake", model="test", request_key=uuid4().hex,
            reserved_input_tokens=100, reserved_output_tokens=20, reserved_cost_microusd=50,
            usage=usage, price_snapshot={}, billing_state=BillingState.UNKNOWN,
            version=0, created_at=NOW, updated_at=NOW,
        ))
    report = reports.status(project.id)
    assert report.local_usage.input_tokens == 20
    assert report.local_usage.reasoning_tokens is None
    assert report.supervisor_usage.recorded_calls == 2
    assert report.supervisor_usage.calls_with_usage == 1
    assert report.supervisor_usage.input_tokens is None
    assert report.supervisor_usage.unresolved_calls == 2
    assert not report.supervisor_usage.cost_complete


def test_frozen_canonical_lineage_inherits_frontier_assistance(state):
    store, project, task, reports = state
    child = task.model_copy(update={"id": uuid4(), "parent_id": task.id})
    store.create_task(child)
    plan = {"canonical_task_ids": [str(task.id)], "human_rescued_task_ids": []}
    with store.database.transaction() as tx:
        tx.execute("UPDATE projects SET plan_json=? WHERE id=?", (json.dumps(plan), str(project.id)))
        tx.execute("UPDATE tasks SET status='integrated',integrated_sha=? WHERE id=?", (SHA, str(child.id)))
        tx.execute(
            "INSERT INTO escalations VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (str(uuid4()), str(project.id), str(child.id), "repeated_distinct_failures", HASH,
             "resolved", "response", HASH, 0, NOW.isoformat(), NOW.isoformat()),
        )
    report = reports.status(project.id)
    assert report.autonomy.canonical_task_count == 1
    assert report.autonomy.canonical_frontier_assisted == 1
    assert report.autonomy.canonical_completed_locally == 0
    assert report.autonomy.human_rescue_rate == 0.0
    assert report.escalations.by_reason == {"repeated_distinct_failures": 1}
    with store.database.transaction() as tx:
        tx.execute("DELETE FROM escalations")
    assert reports.status(project.id).autonomy.local_completion_rate == 1.0


def test_canonical_metrics_missing_human_attribution_stay_unavailable(state):
    store, project, task, reports = state
    with store.database.transaction() as tx:
        tx.execute("UPDATE projects SET plan_json=? WHERE id=?", (
            json.dumps({"canonical_task_ids": [str(task.id)]}), str(project.id),
        ))
    report = reports.status(project.id)
    assert report.autonomy.canonical_task_count == 1
    assert report.autonomy.local_completion_rate is None
    assert report.autonomy.human_rescue_rate is None
    assert "Human-rescue" in report.autonomy.unavailable_reason


def test_bounded_event_details_do_not_change_total_or_last_recovery(state):
    store, project, _, reports = state
    _event(store, project, "crash_reconciled")
    for _ in range(DETAIL_LIMIT + 2):
        _event(store, project, "tool_completed")
    report = reports.status(project.id)
    assert len(report.recent_events) == DETAIL_LIMIT
    assert report.omitted_details["recent_events"] == 3
    assert report.last_recovery_event.event_type == "crash_reconciled"


def test_content_addressed_durable_report_does_not_register_sql_metadata(state):
    store, project, _, reports = state
    before = store.database._writer.total_changes
    result = reports.persist_report(project.id)
    assert store.database._writer.total_changes == before
    assert result == reports.persist_report(project.id)
    path = store.database.state_root / result.relative_path
    assert path.read_bytes() == canonical_json_bytes(result.report)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == result.sha256
    assert result.artifact.redacted
    assert result.artifact.retention_class.value == "audit"
    assert store.database.fetch_one("SELECT count(*) FROM artifacts")[0] == 0
    path.write_bytes(b"corrupted")
    with pytest.raises(ExchangeValidationError):
        reports.persist_report(project.id)


def test_report_persistence_rejects_hardlinked_artifact(state):
    store, project, _, reports = state
    result = reports.persist_report(project.id)
    path = store.database.state_root / result.relative_path
    alias = path.parent / "alias.json"
    alias.hardlink_to(path)
    from localforge.errors import PathSecurityError
    with pytest.raises(PathSecurityError, match="hardlinked"):
        reports.persist_report(project.id)


def test_runtime_usage_events_report_only_measured_values(state):
    store, project, task, reports = state
    attempt = _attempt(store, task)
    for input_tokens, output_tokens, latency in [(20, 5, 30), (40, 10, 60)]:
        _event(
            store, project, "local_model_usage", attempt=attempt, provider="local",
            model="PRIVATE_MODEL_LABEL", input_tokens=input_tokens, output_tokens=output_tokens,
            cached_tokens=0, latency_ms=latency, estimated_cost_usd=0.0,
            prompt="PRIVATE_PROMPT", response="PRIVATE_RESPONSE",
        )
    usage = reports.status(project.id).local_usage
    assert usage.recorded_calls == usage.calls_with_usage == 2
    assert usage.input_tokens == 60 and usage.output_tokens == 15
    assert usage.cached_tokens == 0 and usage.latency_ms_total == 90
    assert usage.cache_write_tokens is None and usage.reasoning_tokens is None
    assert usage.cost_complete and usage.settled_cost_microusd == 0
    assert usage.measurement_scope == "Persisted local-model usage events only"
    assert b"PRIVATE" not in canonical_json_bytes(reports.status(project.id))
    _event(store, project, "local_model_usage", input_tokens=True, output_tokens=-1)
    usage = reports.status(project.id).local_usage
    assert usage.input_tokens is None and usage.output_tokens is None
    assert usage.settled_cost_microusd is None and not usage.cost_complete


def test_local_ledger_is_authoritative_over_legacy_usage_events(state):
    store, project, task, reports = state
    _event(store, project, "local_model_usage", input_tokens=200, output_tokens=100, estimated_cost_usd=0.0)
    store.create_model_call(ModelCallRecord(
        id=uuid4(), project_id=project.id, task_id=task.id, role="worker", provider="local",
        model="test", request_key=uuid4().hex, reserved_input_tokens=100,
        reserved_output_tokens=20, reserved_cost_microusd=0,
        usage={"input_tokens": 20, "output_tokens": 5}, price_snapshot={},
        billing_state=BillingState.UNKNOWN, version=0, created_at=NOW, updated_at=NOW,
    ))
    usage = reports.status(project.id).local_usage
    assert usage.recorded_calls == 1 and usage.input_tokens == 20 and usage.output_tokens == 5
    assert usage.measurement_scope == "Persisted model-call ledger only"


def test_verification_events_are_deduplicated_and_expose_only_hash_artifacts(state):
    store, project, task, reports = state
    attempt = _attempt(store, task)
    durable_run, event_run = uuid4(), uuid4()
    with store.database.transaction() as tx:
        tx.execute(
            "INSERT INTO verification_runs VALUES (?,?,?,?,?,?,?,?,?,?)",
            (str(durable_run), str(attempt.id), None, SHA, HASH, HASH, "pass", "[]", "[]", NOW.isoformat()),
        )
    _event(store, project, "verification_completed", attempt=attempt, run_id=str(durable_run), status="fail")
    for _ in range(2):
        _event(
            store, project, "verification_completed", attempt=attempt, run_id=str(event_run), status="fail",
            commands=[{
                "command_id": "pytest", "status": "fail", "exit_code": 1, "duration_ms": 12,
                "stdout": {"relative_path": f"projects/{project.id.hex}/artifacts/{HASH[:2]}/{HASH}", "content_hash": HASH, "text": "PRIVATE_LOG"},
                "stderr": {"relative_path": "../PRIVATE_PATH", "content_hash": HASH},
            }],
        )
    report = reports.status(project.id)
    assert report.verification.total == 2
    assert report.verification.by_state == {"pass": 1, "fail": 1}
    assert len(report.verification_failures) == 1 and report.verification_failures[0].run_id == event_run
    event_result = next(result for result in report.verification_results if result.run_id == event_run)
    assert event_result.commands[0].stdout.content_hash == HASH
    assert event_result.commands[0].stderr is None
    assert b"PRIVATE" not in canonical_json_bytes(report)


def test_budget_matches_chargeable_reservations_and_keeps_unknown_fence(state):
    store, project, task, reports = state
    unknown_id = uuid4()
    with store.database.transaction() as tx:
        for reservation, status, reserved, actual in [
            (unknown_id, "unknown", 500_000, None),
            (uuid4(), "settled", 100, 25),
            (uuid4(), "released", 2_000_000, None),
        ]:
            tx.execute(
                "INSERT INTO budget_reservations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (str(reservation), str(project.id), str(task.id), str(reservation),
                 100, 20, reserved, actual, status, NOW.date().isoformat(), 0, NOW.isoformat(), NOW.isoformat()),
            )
    store.create_model_call(ModelCallRecord(
        id=uuid4(), project_id=project.id, task_id=task.id, reservation_id=unknown_id,
        role="supervisor", provider="chatgpt", model="test", request_key=str(unknown_id),
        reserved_input_tokens=100, reserved_output_tokens=20, reserved_cost_microusd=500_000,
        price_snapshot={}, billing_state=BillingState.UNKNOWN, version=0, created_at=NOW, updated_at=NOW,
    ))
    budget = reports.status(project.id).budget
    assert budget.max_calls_per_project == 6 and budget.max_project_cost_microusd == 3_000_000
    assert budget.charged_calls == 2 and budget.charged_cost_microusd == 500_025
    assert budget.available_calls == 4 and budget.available_cost_microusd == 2_499_975
    assert budget.unresolved_supervisor_calls == 1
    assert not budget.project_call_cap_reached
    assert "global daily cap is not included" in budget.measurement_scope


def test_unresolved_frontier_attribution_never_claims_local_completion(state):
    store, project, task, reports = state
    with store.database.transaction() as tx:
        tx.execute("UPDATE projects SET plan_json=? WHERE id=?", (
            json.dumps({"canonical_task_ids": [str(task.id)], "human_rescued_task_ids": []}), str(project.id),
        ))
        tx.execute("UPDATE tasks SET status='integrated',integrated_sha=? WHERE id=?", (SHA, str(task.id)))
    store.create_model_call(ModelCallRecord(
        id=uuid4(), project_id=project.id, task_id=task.id, role="supervisor", provider="chatgpt",
        model="test", request_key=uuid4().hex, reserved_input_tokens=100,
        reserved_output_tokens=20, reserved_cost_microusd=0, price_snapshot={},
        billing_state=BillingState.UNKNOWN, version=0, created_at=NOW, updated_at=NOW,
    ))
    autonomy = reports.status(project.id).autonomy
    assert autonomy.canonical_task_count == 1 and autonomy.canonical_human_rescued == 0
    assert autonomy.human_rescue_rate == 0.0
    assert autonomy.canonical_completed_locally is None and autonomy.canonical_frontier_assisted is None
    assert autonomy.local_completion_rate is None
    assert "unresolved" in autonomy.unavailable_reason


def test_report_byte_bound_preserves_totals_and_records_omitted_details(state):
    store, project, task, reports = state
    attempt = _attempt(store, task)
    commands = [{
        "command_id": "pytest", "status": "pass", "exit_code": 0, "duration_ms": 10,
        "stdout": {"relative_path": f"projects/{project.id.hex}/artifacts/{HASH[:2]}/{HASH}", "content_hash": HASH},
        "stderr": {"relative_path": f"projects/{project.id.hex}/artifacts/{HASH[:2]}/{HASH}", "content_hash": HASH},
    }] * DETAIL_LIMIT
    for _ in range(20):
        _event(store, project, "verification_completed", attempt=attempt,
               run_id=str(uuid4()), status="pass", commands=commands)
    report = reports.status(project.id)
    assert report.verification.total == 20
    assert len(canonical_json_bytes(report)) <= MAX_REPORT_BYTES
    assert len(report.verification_results) < 20
    assert report.omitted_details["verification_results"] == 20 - len(report.verification_results)
    response = ControlResponse(operation_id=uuid4(), project_id=project.id, project_version=project.version,
        status="completed", result={"report": report.model_dump(mode="json"), "summary": render_summary(report)})
    assert response.result["report"]["verification"]["total"] == 20


@pytest.mark.parametrize("kind", ["recovery.completed", "recovery.fenced"])
def test_runtime_recovery_event_names_remain_visible(state, kind):
    store, project, _, reports = state
    _event(store, project, kind, outcome="PRIVATE_OUTCOME")
    report = reports.status(project.id)
    assert report.last_recovery_event.event_type == kind
    assert b"PRIVATE" not in canonical_json_bytes(report)


def test_verification_artifact_ref_cannot_cross_project_boundary(state):
    store, project, task, reports = state
    attempt = _attempt(store, task)
    _event(store, project, "verification_completed", attempt=attempt, run_id=str(uuid4()), status="pass",
        commands=[{"command_id": "pytest", "status": "pass", "exit_code": 0, "duration_ms": 1,
            "stdout": {"relative_path": f"projects/{uuid4().hex}/artifacts/{HASH[:2]}/{HASH}", "content_hash": HASH},
            "stderr": {"relative_path": f"artifacts/{HASH[:2]}/{HASH}", "content_hash": HASH}}])
    command = reports.status(project.id).verification_results[0].commands[0]
    assert command.stdout is None and command.stderr is None


def test_worker_action_events_show_latest_active_attempt_action_only(state):
    store, project, task, reports = state
    attempt = _attempt(store, task)
    _event(store, project, "worker_action", attempt=attempt, role="worker", status="running",
           tool_name="apply_patch", tool_status="running", prompt="PRIVATE_PROMPT")
    _event(store, project, "worker_action", attempt=attempt, role="worker", status="completed",
           tool_name="run_check", tool_status="error", log="PRIVATE_LOG")
    report = reports.status(project.id)
    assert len(report.current_worker_actions) == 1
    action = report.current_worker_actions[0]
    assert action.attempt_id == attempt.id and action.role == "worker" and action.status == "completed"
    assert action.tool_name == "run_check" and action.tool_status == "error"
    assert b"PRIVATE" not in canonical_json_bytes(report)
    with store.database.transaction() as tx:
        tx.execute("UPDATE attempts SET status='interrupted',finished_at=? WHERE id=?",
                   (NOW.isoformat(), str(attempt.id)))
    assert not reports.status(project.id).current_worker_actions


@pytest.mark.parametrize("kind", ["sandbox_requested", "sandbox_stopped", "sandbox_state_unknown"])
def test_sandbox_status_reflects_recorded_evidence_without_host_probe(state, kind):
    store, project, _, reports = state
    _event(store, project, kind, run_id=str(uuid4()), detail="PRIVATE_DETAIL")
    report = reports.status(project.id)
    assert report.sandbox.state == kind and report.sandbox.last_event.event_type == kind
    assert "not a live host probe" in report.sandbox.measurement_scope
    assert b"PRIVATE" not in canonical_json_bytes(report)


@pytest.mark.parametrize("status", list(ProjectStatus))
def test_every_project_state_has_a_readable_status_report(state, status):
    store, project, _, reports = state
    with store.database.transaction() as tx:
        tx.execute("UPDATE projects SET status=? WHERE id=?", (status.value, str(project.id)))
    report = reports.status(project.id)
    assert report.project_status is status
    assert status.value in render_summary(report)
    assert ProjectReport.model_validate_json(canonical_json_bytes(report)) == report
