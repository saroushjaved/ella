"""Bounded operator reports from one committed, read-only state snapshot.

Free-form logs, prompts, configuration, and event payloads are deliberately not
part of this public schema. Missing measurements stay null, never estimated.
The conductor may register a returned artifact; this service never writes SQL.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Annotated
from uuid import UUID

from pydantic import UUID4, Field, ValidationError

from localforge.domain._base import (
    GitObjectId,
    GitRef,
    RelativePath,
    SchemaModel,
    Sha256,
    ShortText,
    UtcDateTime,
)
from localforge.domain.attempt import AttemptStatus
from localforge.domain.execution import ArtifactKind, ArtifactRef, RetentionClass
from localforge.domain.project import ProjectStatus, SupervisorPolicySnapshot
from localforge.domain.task import TaskStatus
from localforge.errors import PersistenceError
from localforge.persistence.store import StateStore
from localforge.security.paths import inspect_directory, read_verified_regular_file
from localforge.serialization import canonical_json_bytes

DETAIL_LIMIT = 100
MAX_REPORT_BYTES = 180 * 1024
MAX_REPORT_NODES = 3500
NonnegativeInt = Annotated[int, Field(ge=0)]


def _safe_code(value: object) -> str:
    """Expose machine labels, never free-form prose from durable state."""
    return value if isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9_.]{0,63}", value) else "unavailable"


def _next_action(status: str) -> str:
    return {
        "active": "Local worker or verification is running",
        "candidate": "Publish the verified candidate",
        "integrating": "Reconcile or finish the integration intent",
    }[status]


def _time(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _uuid(value: str | None) -> UUID | None:
    return UUID(value) if value else None


class StateCounts(SchemaModel):
    total: int = Field(ge=0)
    by_state: dict[str, NonnegativeInt]


class TaskSummary(SchemaModel):
    task_id: UUID4
    status: TaskStatus
    active_attempt_id: UUID4 | None = None
    next_action: ShortText | None = None


class AttemptSummary(SchemaModel):
    attempt_id: UUID4
    task_id: UUID4
    status: AttemptStatus
    kind: ShortText


class DependencyBlocker(SchemaModel):
    task_id: UUID4
    prerequisite_id: UUID4
    prerequisite_status: TaskStatus
    dependency_type: ShortText


class EventSummary(SchemaModel):
    sequence: int = Field(ge=1)
    event_type: ShortText
    task_id: UUID4 | None = None
    attempt_id: UUID4 | None = None
    occurred_at: UtcDateTime


class WorkerAction(SchemaModel):
    attempt_id: UUID4
    role: ShortText
    status: ShortText
    tool_name: ShortText | None = None
    tool_status: ShortText | None = None


class VerificationFailure(SchemaModel):
    run_id: UUID4
    attempt_id: UUID4
    integration_id: UUID4 | None = None
    status: ShortText
    tree_sha: GitObjectId | None = None
    occurred_at: UtcDateTime


class CheckArtifact(SchemaModel):
    relative_path: RelativePath
    content_hash: Sha256


class CheckSummary(SchemaModel):
    command_id: ShortText
    status: ShortText
    exit_code: int | None = None
    duration_ms: int | None = Field(default=None, ge=0)
    stdout: CheckArtifact | None = None
    stderr: CheckArtifact | None = None


class VerificationSummary(SchemaModel):
    run_id: UUID4
    attempt_id: UUID4
    status: ShortText
    commands: tuple[CheckSummary, ...] = Field(max_length=DETAIL_LIMIT)


class IntegrationSummary(SchemaModel):
    integration_id: UUID4
    task_id: UUID4
    state: ShortText
    candidate_sha: GitObjectId
    published_sha: GitObjectId | None = None


class UsageSummary(SchemaModel):
    recorded_calls: int = Field(ge=0)
    calls_with_usage: int = Field(ge=0)
    unresolved_calls: int = Field(ge=0)
    input_tokens: int | None = Field(default=None, ge=0)
    cached_tokens: int | None = Field(default=None, ge=0)
    cache_write_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    reasoning_tokens: int | None = Field(default=None, ge=0)
    latency_ms_total: int | None = Field(default=None, ge=0)
    reserved_cost_microusd: int = Field(ge=0)
    settled_cost_microusd: int | None = Field(default=None, ge=0)
    cost_complete: bool
    measurement_scope: ShortText = "Persisted model-call ledger only"


class BudgetSummary(SchemaModel):
    supervisor_enabled: bool
    automatic_escalation: bool
    max_calls_per_project: int = Field(ge=0)
    max_project_cost_microusd: int = Field(ge=0)
    charged_calls: int = Field(ge=0)
    charged_cost_microusd: int = Field(ge=0)
    available_calls: int = Field(ge=0)
    available_cost_microusd: int = Field(ge=0)
    unresolved_supervisor_calls: int = Field(ge=0)
    project_call_cap_reached: bool
    measurement_scope: ShortText = "Project reservations and frozen project caps; global daily cap is not included"


class EscalationSummary(SchemaModel):
    total: int = Field(ge=0)
    by_state: dict[str, NonnegativeInt]
    by_reason: dict[str, NonnegativeInt]


class AutonomySummary(SchemaModel):
    canonical_task_count: int | None = Field(default=None, ge=0)
    canonical_completed_locally: int | None = Field(default=None, ge=0)
    canonical_frontier_assisted: int | None = Field(default=None, ge=0)
    canonical_human_rescued: int | None = Field(default=None, ge=0)
    local_completion_rate: float | None = Field(default=None, ge=0, le=1)
    human_rescue_rate: float | None = Field(default=None, ge=0, le=1)
    unavailable_reason: ShortText | None = None


class SandboxSummary(SchemaModel):
    state: ShortText = "unavailable"
    last_event: EventSummary | None = None
    measurement_scope: ShortText = "Last recorded Sandbox lifecycle event; not a live host probe"


class ProjectReport(SchemaModel):
    project_id: UUID4
    project_status: ProjectStatus
    project_version: int = Field(ge=0)
    plan_version: int = Field(ge=1)
    generated_at: UtcDateTime
    project_wall_clock_seconds: float = Field(ge=0)
    integration_ref: GitRef
    integration_tip: GitObjectId
    tasks: StateCounts
    attempts: StateCounts
    active_tasks: tuple[TaskSummary, ...] = Field(max_length=DETAIL_LIMIT)
    active_attempts: tuple[AttemptSummary, ...] = Field(max_length=DETAIL_LIMIT)
    dependency_blockers: tuple[DependencyBlocker, ...] = Field(max_length=DETAIL_LIMIT)
    current_worker_actions: tuple[WorkerAction, ...] = Field(max_length=DETAIL_LIMIT)
    verification: StateCounts
    verification_results: tuple[VerificationSummary, ...] = Field(max_length=DETAIL_LIMIT)
    verification_failures: tuple[VerificationFailure, ...] = Field(max_length=DETAIL_LIMIT)
    integrations: StateCounts
    integration_history: tuple[IntegrationSummary, ...] = Field(max_length=DETAIL_LIMIT)
    local_usage: UsageSummary
    supervisor_usage: UsageSummary
    budget: BudgetSummary
    escalations: EscalationSummary
    autonomy: AutonomySummary
    sandbox: SandboxSummary
    recent_events: tuple[EventSummary, ...] = Field(max_length=DETAIL_LIMIT)
    last_recovery_event: EventSummary | None = None
    omitted_details: dict[str, NonnegativeInt]


class PersistedReport(SchemaModel):
    report: ProjectReport
    artifact: ArtifactRef

    @property
    def sha256(self) -> str:
        return self.artifact.sha256

    @property
    def relative_path(self) -> str:
        return self.artifact.relative_path


def _event(row: sqlite3.Row) -> EventSummary:
    return EventSummary(
        sequence=row["sequence"], event_type=_safe_code(row["event_type"]),
        task_id=_uuid(row["task_id"]), attempt_id=_uuid(row["attempt_id"]),
        occurred_at=_time(row["occurred_at"]),
    )


def _counts(connection: sqlite3.Connection, sql: str, project: str) -> StateCounts:
    rows = connection.execute(sql, (project,)).fetchall()
    states: dict[str, int] = {}
    for row in rows:
        code = _safe_code(row["state"])
        states[code] = states.get(code, 0) + int(row["amount"])
    return StateCounts(total=sum(states.values()), by_state=states)


def _envelope_size(report: ProjectReport) -> tuple[int, int]:
    """Leave room inside IPC's byte/node caps for the full status envelope."""
    document = {"report": report.model_dump(mode="json"), "summary": render_summary(report)}
    byte_length = len(json.dumps(document, ensure_ascii=False, allow_nan=False).encode("utf-8"))
    pending: list[object] = [document]
    nodes = 0
    while pending:
        item = pending.pop()
        nodes += 1
        if isinstance(item, dict):
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)
    return byte_length, nodes


def _usage(
    rows: list[sqlite3.Row | Mapping[str, object]], *, local: bool,
    event_backed: bool = False,
) -> UsageSummary:
    calls = [row for row in rows if row["billing_state"] != "released"]
    parsed = [json.loads(row["usage_json"]) if row["usage_json"] else None for row in calls]
    usage = [item if isinstance(item, dict) else None for item in parsed]

    def total(*keys: str) -> int | None:
        values = []
        for document in usage:
            value = next((document[key] for key in keys if document and key in document), None)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                return None
            values.append(value)
        # No local call rows does not prove that a legacy worker used no tokens.
        return sum(values) if values or not local else None

    settled = [row for row in calls if row["billing_state"] == "settled"]
    actual = [row["actual_cost_microusd"] for row in settled]
    complete = (bool(calls) or not local) and all(value is not None for value in actual) and all(
        row["billing_state"] == "settled" for row in calls
    )
    return UsageSummary(
        recorded_calls=len(rows), calls_with_usage=sum(item is not None for item in usage),
        unresolved_calls=sum(row["billing_state"] in {"reserved", "unknown"} for row in calls),
        input_tokens=total("input_tokens"), cached_tokens=total("cached_tokens", "cached_input_tokens"),
        cache_write_tokens=total("cache_write_tokens"), output_tokens=total("output_tokens"),
        reasoning_tokens=total("reasoning_tokens"),
        latency_ms_total=total("latency_ms"),
        reserved_cost_microusd=sum(row["reserved_cost_microusd"] for row in calls),
        settled_cost_microusd=sum(actual) if (actual or not local) and all(value is not None for value in actual) else None,
        cost_complete=complete,
        measurement_scope="Persisted local-model usage events only" if event_backed else "Persisted model-call ledger only",
    )


def _check_artifact(document: object, project_id: str) -> CheckArtifact | None:
    if not isinstance(document, dict):
        return None
    try:
        artifact = CheckArtifact(
            relative_path=document["relative_path"],
            content_hash=document.get("content_hash", document.get("sha256")),
        )
    except (KeyError, ValidationError):
        return None
    # Verification output is always stored under its content hash. Do not expose
    # repository paths or arbitrary names smuggled through an event payload.
    expected = f"projects/{UUID(project_id).hex}/artifacts/{artifact.content_hash[:2]}/{artifact.content_hash}"
    return artifact if artifact.relative_path == expected else None


def _commands(document: object, project_id: str) -> tuple[CheckSummary, ...]:
    if not isinstance(document, list):
        return ()
    values = []
    for item in document[:DETAIL_LIMIT]:
        if not isinstance(item, dict) or not item.get("command_id") or not item.get("status"):
            continue
        code, duration = item.get("exit_code"), item.get("duration_ms")
        values.append(CheckSummary(
            command_id=_safe_code(item["command_id"]), status=_safe_code(item["status"]),
            exit_code=code if type(code) is int else None,
            duration_ms=duration if type(duration) is int and duration >= 0 else None,
            stdout=_check_artifact(item.get("stdout"), project_id),
            stderr=_check_artifact(item.get("stderr"), project_id),
        ))
    return tuple(values)


def _autonomy(
    plan: dict[str, object], task_rows: list[sqlite3.Row], calls: list[sqlite3.Row],
    escalations: list[sqlite3.Row],
) -> AutonomySummary:
    canonical = plan.get("canonical_task_ids")
    if not isinstance(canonical, list) or not canonical:
        return AutonomySummary(unavailable_reason="Frozen canonical task IDs are not persisted")
    tasks = {row["id"]: row for row in task_rows}
    if len(canonical) != len({str(item) for item in canonical}) or any(
        not isinstance(item, str) or item not in tasks for item in canonical
    ):
        return AutonomySummary(unavailable_reason="Frozen canonical task IDs are invalid or missing")
    assisted = {
        row["task_id"] for row in calls
        if row["role"] == "supervisor" and row["billing_state"] == "settled" and row["task_id"]
    } | {
        row["task_id"] for row in escalations
        if row["state"] == "resolved" and row["task_id"]
    }
    uncertain = {
        row["task_id"] for row in calls
        if row["role"] == "supervisor" and row["billing_state"] in {"reserved", "unknown"} and row["task_id"]
    } | {
        row["task_id"] for row in escalations
        if row["state"] in {"reserved", "in_flight", "failed", "unknown"} and row["task_id"]
    }
    # A project-level unresolved escalation cannot be attributed to a task.
    uncertain_project = any(
        row["role"] == "supervisor" and row["billing_state"] in {"reserved", "unknown"} and not row["task_id"]
        for row in calls
    ) or any(
        row["state"] in {"reserved", "in_flight", "failed", "unknown"} and not row["task_id"]
        for row in escalations
    )
    flags = plan.get("frontier_assisted_task_ids", [])
    if isinstance(flags, list):
        assisted.update(item for item in flags if isinstance(item, str))
    rescued = plan.get("human_rescued_task_ids")
    human = set(rescued) if isinstance(rescued, list) and all(isinstance(i, str) for i in rescued) else None
    children: dict[str, list[str]] = {}
    for row in task_rows:
        if row["parent_id"]:
            children.setdefault(row["parent_id"], []).append(row["id"])
    local_count = assisted_count = human_count = 0
    uncertain_frontier = uncertain_project
    for root in canonical:
        family, pending = set(), [root]
        while pending:
            current = pending.pop()
            if current in family:
                return AutonomySummary(unavailable_reason="Canonical task lineage contains a cycle")
            family.add(current)
            pending.extend(children.get(current, []))
        # An ancestor's assistance is inherited by every replanned descendant.
        ancestor = tasks[root]["parent_id"]
        while ancestor and ancestor in tasks:
            if ancestor in family:
                return AutonomySummary(unavailable_reason="Canonical task lineage contains a cycle")
            family.add(ancestor)
            ancestor = tasks[ancestor]["parent_id"]
        has_assist = bool(family & assisted)
        uncertain_frontier |= bool(family & uncertain)
        has_human = bool(family & human) if human is not None else None
        leaves = [item for item in family if not children.get(item)]
        complete = tasks[root]["status"] == "integrated" or bool(leaves) and all(
            tasks[item]["status"] == "integrated" for item in leaves
        )
        assisted_count += has_assist
        human_count += bool(has_human)
        local_count += bool(complete and not has_assist and has_human is False)
    count = len(canonical)
    attributable = human is not None and not uncertain_frontier
    unavailable = []
    if human is None:
        unavailable.append("Human-rescue attribution is not persisted")
    if uncertain_frontier:
        unavailable.append("Frontier-assistance attribution has an unresolved call or escalation")
    return AutonomySummary(
        canonical_task_count=count, canonical_frontier_assisted=assisted_count if not uncertain_frontier else None,
        canonical_completed_locally=local_count if attributable else None,
        canonical_human_rescued=human_count if human is not None else None,
        local_completion_rate=local_count / count if attributable else None,
        human_rescue_rate=human_count / count if human is not None else None,
        unavailable_reason="; ".join(unavailable) if unavailable else None,
    )


def _budget(connection: sqlite3.Connection, project: str, policy_json: str, calls: list[sqlite3.Row]) -> BudgetSummary:
    policy = SupervisorPolicySnapshot.model_validate_json(policy_json)
    row = connection.execute(
        "SELECT count(*) AS calls,coalesce(sum(CASE WHEN state='settled' THEN "
        "coalesce(actual_cost_microusd,reserved_cost_microusd) ELSE reserved_cost_microusd END),0) "
        "AS cost FROM budget_reservations WHERE project_id=? AND state IN ('reserved','settled','unknown')",
        (project,),
    ).fetchone()
    ceiling = round(policy.max_project_cost_usd * 1_000_000)
    return BudgetSummary(
        supervisor_enabled=policy.enabled, automatic_escalation=policy.automatic,
        max_calls_per_project=policy.max_calls_per_project, max_project_cost_microusd=ceiling,
        charged_calls=row["calls"], charged_cost_microusd=row["cost"],
        available_calls=max(0, policy.max_calls_per_project - row["calls"]),
        available_cost_microusd=max(0, ceiling - row["cost"]),
        unresolved_supervisor_calls=sum(
            item["role"] == "supervisor" and item["billing_state"] in {"reserved", "unknown"} for item in calls
        ),
        project_call_cap_reached=row["calls"] >= policy.max_calls_per_project,
    )


class ReportService:
    def __init__(self, store: StateStore, state_root: Path) -> None:
        self.store = store
        self.state_root = Path(os.path.abspath(state_root))
        if self.state_root != store.database.state_root:
            raise PersistenceError("report root must be the database's owned state root")

    def status(self, project_id: UUID) -> ProjectReport:
        """Return one consistent snapshot without writing or running host probes."""
        project = str(project_id)
        omitted: dict[str, int] = {}
        with self.store.database.read_transaction() as connection:
            row = connection.execute("SELECT * FROM projects WHERE id=?", (project,)).fetchone()
            if row is None:
                raise PersistenceError("project does not exist")

            def detail(name: str, sql: str) -> list[sqlite3.Row]:
                values = connection.execute(sql, (project,)).fetchall()
                omitted[name] = max(0, len(values) - DETAIL_LIMIT)
                return values[:DETAIL_LIMIT]

            task_rows = connection.execute(
                "SELECT id,parent_id,status FROM tasks WHERE project_id=?", (project,),
            ).fetchall()
            tasks = _counts(connection, "SELECT status AS state,count(*) AS amount FROM tasks "
                            "WHERE project_id=? GROUP BY status", project)
            attempts = _counts(connection, "SELECT a.status AS state,count(*) AS amount FROM attempts a "
                               "JOIN tasks t ON a.task_id=t.id WHERE t.project_id=? GROUP BY a.status", project)
            active_tasks = tuple(TaskSummary(
                task_id=UUID(item["id"]), status=TaskStatus(item["status"]),
                active_attempt_id=_uuid(item["active_attempt_id"]),
                next_action=_next_action(item["status"]),
            ) for item in detail("active_tasks", "SELECT id,status,active_attempt_id,next_action FROM tasks "
                                 "WHERE project_id=? AND status IN ('active','candidate','integrating') ORDER BY id"))
            active_attempts = tuple(AttemptSummary(
                attempt_id=UUID(item["id"]), task_id=UUID(item["task_id"]),
                status=AttemptStatus(item["status"]), kind=_safe_code(item["kind"]),
            ) for item in detail("active_attempts", "SELECT a.id,a.task_id,a.status,a.kind FROM attempts a "
                                 "JOIN tasks t ON t.id=a.task_id WHERE t.project_id=? "
                                 "AND a.status IN ('preparing','running','verifying') ORDER BY a.id"))
            blockers = tuple(DependencyBlocker(
                task_id=UUID(item["task_id"]), prerequisite_id=UUID(item["prerequisite_id"]),
                prerequisite_status=TaskStatus(item["status"]), dependency_type=item["dependency_type"],
            ) for item in detail("dependency_blockers", "SELECT d.*,p.status FROM task_dependencies d "
                                 "JOIN tasks p ON p.id=d.prerequisite_id JOIN tasks t ON t.id=d.task_id "
                                 "WHERE d.project_id=? AND p.status!='integrated' "
                                 "AND t.status IN ('pending','blocked') ORDER BY d.task_id,d.position"))
            actions = tuple(WorkerAction(
                attempt_id=UUID(item["attempt_id"]), role=_safe_code(item["role"]),
                status=_safe_code(item["status"]),
                tool_name=_safe_code(item["tool_name"]) if item["tool_name"] else None,
                tool_status=_safe_code(item["tool_status"]) if item["tool_status"] else None,
            ) for item in detail("current_worker_actions", "SELECT r.attempt_id,r.role,r.status,c.tool_name,"
                                 "c.status AS tool_status FROM agent_runs r JOIN attempts a ON a.id=r.attempt_id "
                                 "JOIN tasks t ON t.id=a.task_id LEFT JOIN tool_calls c ON c.id=(SELECT id "
                                 "FROM tool_calls WHERE agent_run_id=r.id ORDER BY sequence DESC LIMIT 1) "
                                 "WHERE t.project_id=? AND a.status IN ('preparing','running','verifying') "
                                 "AND r.finished_at IS NULL ORDER BY r.created_at DESC,r.id"))
            action_values = list(actions)
            recorded_attempts = {str(item.attempt_id) for item in actions}
            for item in connection.execute(
                "SELECT e.attempt_id,e.payload_json FROM events e JOIN attempts a ON a.id=e.attempt_id "
                "JOIN tasks t ON t.id=a.task_id WHERE e.project_id=? "
                "AND a.status IN ('preparing','running','verifying') AND e.event_type='worker_action' "
                "AND e.sequence=(SELECT max(sequence) FROM events latest WHERE latest.project_id=e.project_id "
                "AND latest.attempt_id=e.attempt_id AND latest.event_type='worker_action') ORDER BY e.sequence DESC",
                (project,),
            ).fetchall():
                if item["attempt_id"] in recorded_attempts:
                    continue
                payload = json.loads(item["payload_json"])
                if not isinstance(payload, dict):
                    continue
                action_values.append(WorkerAction(
                    attempt_id=UUID(item["attempt_id"]), role=_safe_code(payload.get("role")),
                    status=_safe_code(payload.get("status")),
                    tool_name=_safe_code(payload["tool_name"]) if payload.get("tool_name") else None,
                    tool_status=_safe_code(payload["tool_status"]) if payload.get("tool_status") else None,
                ))
            omitted["current_worker_actions"] += max(0, len(action_values) - DETAIL_LIMIT)
            actions = tuple(action_values[:DETAIL_LIMIT])
            verification = _counts(connection, "SELECT v.status AS state,count(*) AS amount FROM verification_runs v "
                                   "JOIN attempts a ON a.id=v.attempt_id JOIN tasks t ON t.id=a.task_id "
                                   "WHERE t.project_id=? GROUP BY v.status", project)
            failures = tuple(VerificationFailure(
                run_id=UUID(item["id"]), attempt_id=UUID(item["attempt_id"]),
                integration_id=_uuid(item["integration_id"]), status=_safe_code(item["status"]),
                tree_sha=item["tree_sha"], occurred_at=_time(item["created_at"]),
            ) for item in detail("verification_failures", "SELECT v.* FROM verification_runs v "
                                 "JOIN attempts a ON a.id=v.attempt_id JOIN tasks t ON t.id=a.task_id "
                                 "WHERE t.project_id=? AND v.status!='pass' ORDER BY v.created_at DESC,v.id"))
            verification_rows = connection.execute(
                "SELECT v.id,v.attempt_id,v.status,v.command_summary_json FROM verification_runs v "
                "JOIN attempts a ON a.id=v.attempt_id JOIN tasks t ON t.id=a.task_id "
                "WHERE t.project_id=? ORDER BY v.created_at DESC,v.id", (project,),
            ).fetchall()
            verification_results = [VerificationSummary(
                run_id=UUID(item["id"]), attempt_id=UUID(item["attempt_id"]),
                status=_safe_code(item["status"]), commands=_commands(json.loads(item["command_summary_json"]), project),
            ) for item in verification_rows]
            run_ids = {item["id"] for item in verification_rows}
            # M7's trusted runtime also publishes completed verification as events.
            # A durable SQL run is authoritative when both forms describe the same ID.
            failure_values = list(failures)
            states = dict(verification.by_state)
            for item in connection.execute(
                "SELECT attempt_id,occurred_at,payload_json FROM events WHERE project_id=? "
                "AND event_type='verification_completed' ORDER BY sequence DESC", (project,),
            ).fetchall():
                payload = json.loads(item["payload_json"])
                if not isinstance(payload, dict):
                    continue
                run_id = payload.get("run_id")
                if run_id in run_ids or not isinstance(run_id, str) or not item["attempt_id"]:
                    continue
                try:
                    run_uuid = UUID(run_id)
                except ValueError:
                    continue
                if run_uuid.version != 4:
                    continue
                run_ids.add(run_id)
                state = _safe_code(payload.get("status", "unavailable"))
                states[state] = states.get(state, 0) + 1
                verification_results.append(VerificationSummary(
                    run_id=run_uuid, attempt_id=UUID(item["attempt_id"]), status=state,
                    commands=_commands(payload.get("commands"), project),
                ))
                if state != "pass":
                    failure_values.append(VerificationFailure(
                        run_id=run_uuid, attempt_id=UUID(item["attempt_id"]), status=state,
                        occurred_at=_time(item["occurred_at"]),
                    ))
            verification = StateCounts(total=sum(states.values()), by_state=states)
            omitted["verification_results"] = max(0, len(verification_results) - DETAIL_LIMIT)
            omitted["verification_failures"] += max(0, len(failure_values) - DETAIL_LIMIT)
            failures = tuple(failure_values[:DETAIL_LIMIT])
            integrations = _counts(connection, "SELECT state,count(*) AS amount FROM integrations "
                                   "WHERE project_id=? GROUP BY state", project)
            history = tuple(IntegrationSummary(
                integration_id=UUID(item["id"]), task_id=UUID(item["task_id"]), state=item["state"],
                candidate_sha=item["candidate_sha"], published_sha=item["published_sha"],
            ) for item in detail("integration_history", "SELECT id,task_id,state,candidate_sha,published_sha "
                                 "FROM integrations WHERE project_id=? ORDER BY created_at DESC,id"))
            calls = connection.execute(
                "SELECT c.*,b.actual_cost_microusd FROM model_calls c LEFT JOIN budget_reservations b "
                "ON c.reservation_id=b.id WHERE c.project_id=? ORDER BY c.id", (project,),
            ).fetchall()
            local_calls: list[sqlite3.Row | Mapping[str, object]] = [item for item in calls if item["role"] != "supervisor"]
            event_backed = not local_calls
            if not local_calls:
                # Event-backed measurements are used only when there is no local
                # ledger, preventing double counting in future ledger migrations.
                for item in connection.execute(
                    "SELECT payload_json FROM events WHERE project_id=? "
                    "AND event_type='local_model_usage' ORDER BY sequence", (project,),
                ).fetchall():
                    payload = json.loads(item["payload_json"])
                    if not isinstance(payload, dict):
                        payload = {}
                    local_calls.append({
                        "billing_state": "settled", "usage_json": json.dumps(payload),
                        "reserved_cost_microusd": 0,
                        "actual_cost_microusd": 0 if payload.get("estimated_cost_usd") == 0 else None,
                    })
            escalation_rows = connection.execute(
                "SELECT task_id,trigger,state FROM escalations WHERE project_id=?", (project,),
            ).fetchall()
            by_state: dict[str, int] = {}
            by_reason: dict[str, int] = {}
            for item in escalation_rows:
                state, reason = _safe_code(item["state"]), _safe_code(item["trigger"])
                by_state[state] = by_state.get(state, 0) + 1
                by_reason[reason] = by_reason.get(reason, 0) + 1
            # Reason cardinality comes from deterministic policy enums in normal state.
            by_reason = dict(sorted(by_reason.items())[:DETAIL_LIMIT])
            events = tuple(_event(item) for item in detail(
                "recent_events", "SELECT sequence,event_type,task_id,attempt_id,occurred_at FROM events "
                "WHERE project_id=? ORDER BY sequence DESC",
            ))
            recovery = connection.execute(
                "SELECT sequence,event_type,task_id,attempt_id,occurred_at FROM events WHERE project_id=? "
                "AND (event_type='crash_reconciled' OR event_type LIKE 'recovery_%' "
                "OR event_type IN ('recovery.completed','recovery.fenced')) ORDER BY sequence DESC LIMIT 1",
                (project,),
            ).fetchone()
            sandbox = connection.execute(
                "SELECT sequence,event_type,task_id,attempt_id,occurred_at FROM events WHERE project_id=? "
                "AND event_type LIKE 'sandbox_%' ORDER BY sequence DESC LIMIT 1", (project,),
            ).fetchone()
            now = self.store._now()
            end = _time(row["updated_at"]) if row["status"] in {"succeeded", "failed", "cancelled"} else now
            result = ProjectReport(
                project_id=project_id, project_status=ProjectStatus(row["status"]),
                project_version=row["version"], plan_version=row["plan_version"], generated_at=now,
                project_wall_clock_seconds=max(0.0, (end - _time(row["created_at"])).total_seconds()),
                integration_ref=row["integration_ref"], integration_tip=row["integration_tip"],
                tasks=tasks, attempts=attempts, active_tasks=active_tasks, active_attempts=active_attempts,
                dependency_blockers=blockers, current_worker_actions=actions,
                verification=verification, verification_failures=failures,
                verification_results=tuple(verification_results[:DETAIL_LIMIT]),
                integrations=integrations, integration_history=history,
                local_usage=_usage(local_calls, local=True, event_backed=event_backed),
                supervisor_usage=_usage([item for item in calls if item["role"] == "supervisor"], local=False),
                budget=_budget(connection, project, row["supervisor_policy_json"], calls),
                escalations=EscalationSummary(total=len(escalation_rows), by_state=by_state, by_reason=by_reason),
                autonomy=_autonomy(json.loads(row["plan_json"]), task_rows, calls, escalation_rows),
                sandbox=SandboxSummary(state=_safe_code(sandbox["event_type"]) if sandbox else "unavailable",
                                       last_event=_event(sandbox) if sandbox else None),
                recent_events=events, last_recovery_event=_event(recovery) if recovery else None,
                omitted_details=omitted,
            )
        detail_fields = (
            "active_tasks", "active_attempts", "dependency_blockers", "current_worker_actions",
            "verification_results", "verification_failures", "integration_history", "recent_events",
        )
        # The status envelope must fit IPC's 192 KiB/4096-node document bounds,
        # including ordinary JSON spacing and its human summary. Retain all
        # aggregate counts while dropping oldest detail rows.
        while True:
            byte_length, nodes = _envelope_size(result)
            if byte_length <= MAX_REPORT_BYTES and nodes <= MAX_REPORT_NODES:
                break
            name = max(detail_fields, key=lambda field: sum(
                len(canonical_json_bytes(value)) for value in getattr(result, field)
            ))
            values = getattr(result, name)
            if not values:
                raise PersistenceError("report aggregate data exceeds the public output bound")
            retained = values[:len(values) // 2]
            omissions = dict(result.omitted_details)
            omissions[name] = omissions.get(name, 0) + len(values) - len(retained)
            result = result.model_copy(update={name: retained, "omitted_details": omissions})
        return result

    def persist_report(self, project_id: UUID) -> PersistedReport:
        """Write a content-addressed audit artifact; caller owns SQL registration."""
        report = self.status(project_id)
        data = canonical_json_bytes(report)
        digest = hashlib.sha256(data).hexdigest()
        relative = f"reports/{project_id.hex}/{digest}.json"
        inspect_directory(self.state_root, trusted_root=self.state_root)
        directory = self.state_root
        for component in ("reports", project_id.hex):
            directory /= component
            directory.mkdir(exist_ok=True)
            inspect_directory(directory, trusted_root=self.state_root)
        destination = self.state_root / relative
        if not destination.exists():
            try:
                with destination.open("xb") as stream:
                    stream.write(data)
                    stream.flush()
                    os.fsync(stream.fileno())
            except FileExistsError:
                pass  # Verify an identical concurrently published artifact below.
        read_verified_regular_file(
            destination, trusted_root=self.state_root, max_bytes=MAX_REPORT_BYTES,
            expected_size=len(data), expected_sha256=digest,
        )
        return PersistedReport(
            report=report,
            artifact=ArtifactRef(sha256=digest, kind=ArtifactKind.REPORT, relative_path=relative,
                                 byte_length=len(data), retention_class=RetentionClass.AUDIT, redacted=True),
        )


def render_summary(report: ProjectReport) -> str:
    def metric(value: float | None) -> str:
        return "unavailable" if value is None else str(value)

    lines = [
        f"Project {report.project_id}: {report.project_status.value} (version {report.project_version})",
        f"Tasks: {report.tasks.total}; active: {len(report.active_tasks)}; attempts: {report.attempts.total}",
        (f"Dependency blockers: {len(report.dependency_blockers)}; verification failures: "
         f"{report.verification.total - report.verification.by_state.get('pass', 0)}"),
        f"Integration tip: {report.integration_tip}; published: {report.integrations.by_state.get('published', 0)}",
        (f"Local calls: {report.local_usage.recorded_calls}; input/output tokens: "
         f"{metric(report.local_usage.input_tokens)}/{metric(report.local_usage.output_tokens)}"),
        (f"Supervisor calls: {report.supervisor_usage.recorded_calls}; unsettled: "
         f"{report.supervisor_usage.unresolved_calls}; settled cost (microUSD): "
         f"{metric(report.supervisor_usage.settled_cost_microusd)} (complete: {report.supervisor_usage.cost_complete})"),
        (f"Project budget: {report.budget.available_calls} calls and {report.budget.available_cost_microusd} "
         "microUSD available; unresolved supervisor calls: "
         f"{report.budget.unresolved_supervisor_calls}"),
        (f"Escalations: {report.escalations.total}; canonical local completion: "
         f"{metric(report.autonomy.canonical_completed_locally)}/{metric(report.autonomy.canonical_task_count)}"),
        f"Sandbox: {report.sandbox.state}",
        f"Last recovery: {report.last_recovery_event.event_type if report.last_recovery_event else 'unavailable'}",
    ]
    if report.autonomy.unavailable_reason:
        lines.append(report.autonomy.unavailable_reason)
    if any(report.omitted_details.values()):
        lines.append("Detail lists are bounded; JSON omitted_details gives omitted counts.")
    return "\n".join(lines)
