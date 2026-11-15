"""Exceptional supervision after the deterministic local repair ladder.

Decisions remain advisory by default. Explicit guided-repair opt-in can authorize
one repair without changing its contract, scope, checks or Git refs. A durable
intent fences every attempted review. Ordinary failures never create a provider.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Callable, Iterable
from pathlib import Path
from uuid import UUID, uuid4

from pydantic import UUID4

from localforge.conductor.recovery_records import (
    MAX_RECORD_BYTES,
    read_record,
    write_record,
)
from localforge.config import Settings, SupervisorSettings
from localforge.context.bundle import build_context_bundle, deterministic_uuid4
from localforge.domain._base import SchemaModel, ShortText
from localforge.domain.attempt import Attempt, AttemptKind, AttemptStatus, FailureClass
from localforge.domain.events import BillingState
from localforge.domain.execution import ArtifactKind, ArtifactRef, InstructionItem, RetentionClass
from localforge.domain.project import Project, ProjectStatus
from localforge.domain.supervisor import (
    AttemptSummary,
    EscalationPacket,
    EscalationTrigger,
    FailureSummary,
    SafetyFlag,
    SupervisorDecision,
    SupervisorDecisionKind,
)
from localforge.domain.task import Task, TaskStatus
from localforge.errors import LocalForgeError, SupervisorPolicyError, SupervisorProtocolError
from localforge.models.protocol import CancellationToken
from localforge.observability.events import EventAppender, EventDraft
from localforge.persistence.store import BudgetCaps, StateStore
from localforge.security import read_verified_regular_file
from localforge.supervisor.budget import BudgetGovernor, UsageSettler
from localforge.supervisor.codex_subscription import (
    CodexExecTransport,
    CodexSubscriptionSupervisor,
)
from localforge.supervisor.packets import PacketBuilder
from localforge.supervisor.pricing import price_snapshot_from_settings
from localforge.supervisor.protocol import SupervisorProvider, SupervisorResult

_ARCHITECTURAL_FAILURES = frozenset({
    FailureClass.IMPLEMENTATION, FailureClass.VERIFICATION, FailureClass.INTEGRATION,
})
_ENVELOPE_RESERVE = 12_000


class EscalationOutcome(SchemaModel):
    called: bool = False
    task_id: UUID4 | None = None
    decision_kind: SupervisorDecisionKind | None = None
    artifact: ArtifactRef | None = None
    safety_flags: tuple[SafetyFlag, ...] = ()
    operator_review_required: bool = True
    reason: ShortText
    next_action: ShortText = "Review the blocked task and recorded evidence before changing its plan."


class ExceptionalEscalation:
    def __init__(self, *, store: StateStore, state_root: Path,
                 settings: Settings | SupervisorSettings,
                 supervisor_factory: Callable[..., SupervisorProvider] | None = None,
                 manager=None) -> None:
        self.store = store
        self.state_root = state_root.resolve()
        if (self.state_root != store.database.state_root
                and store.database.state_root not in self.state_root.parents):
            raise SupervisorPolicyError("supervisor evidence must remain in the owned state root")
        self.settings = settings.supervisor if isinstance(settings, Settings) else settings
        self.supervisor_factory = supervisor_factory
        self.manager = manager
        self.events = EventAppender(store.database)
        self._lock = asyncio.Lock()

    async def review_blocked(self, project: Project, tasks: Iterable[Task], *,
                             cancel: CancellationToken, source_tree_sha: str) -> EscalationOutcome:
        async with self._lock:
            latest = self.store.get_project(project.id)
            if latest is None or latest.version != project.version:
                return EscalationOutcome(reason="stale_project")
            policy = project.supervisor_policy
            if not policy.enabled:
                return EscalationOutcome(reason="supervisor_disabled")
            if not policy.automatic or not self.settings.automatic:
                return EscalationOutcome(reason="automatic_supervision_disabled")
            if cancel.cancelled or project.status not in {ProjectStatus.RUNNING, ProjectStatus.READY}:
                return EscalationOutcome(reason="project_not_running")
            if self.settings.provider != "codex_subscription" and self.supervisor_factory is None:
                return EscalationOutcome(reason="supervisor_provider_unsupported")
            # Supplied task objects are hints; only persisted state admits review.
            ordered = sorted(tasks, key=lambda task: (-task.priority, task.id.hex))
            for hint in ordered:
                task = self.store.get_task(hint.id)
                if task is None or task.project_id != project.id or task.status is not TaskStatus.BLOCKED:
                    continue
                if self.store.database.fetch_one('SELECT 1 FROM supervised_repairs WHERE task_id=?',(str(task.id),)):
                    continue
                history = self._history(task)
                from localforge.conductor.guidance import enabled, observed_failures
                diagnostics = ()
                if enabled(project,self.settings):
                    try:
                        diagnostics = observed_failures(self.store,task,history)
                    except (LocalForgeError,OSError,ValueError,KeyError):
                        return EscalationOutcome(task_id=task.id,reason='supervisor_evidence_invalid')
                if not self._eligible(history,diagnostics=diagnostics):
                    continue
                return await self._review(project, task, history, source_tree_sha, cancel)
            return EscalationOutcome(reason="local_recovery_not_exhausted")

    def _history(self, task: Task) -> tuple[Attempt, ...]:
        rows = self.store.database.fetch_all(
            "SELECT id FROM attempts WHERE task_id=? ORDER BY ordinal,id", (str(task.id),),
        )
        return tuple(self.store.get_attempt(UUID(row["id"])) for row in rows)

    def _eligible(self, history: tuple[Attempt, ...], *, diagnostics=()) -> bool:
        if not history or history[-1].status is not AttemptStatus.FAILED:
            return False
        failures = tuple(attempt for attempt in history
                         if attempt.status is AttemptStatus.FAILED
                         and attempt.failure_class in _ARCHITECTURAL_FAILURES)
        kinds = {attempt.kind for attempt in failures}
        distinct = ({item.fingerprint for item in diagnostics} if diagnostics else
            {attempt.failure_fingerprint for attempt in failures})
        return (
            history[-1] in failures
            and {AttemptKind.LOCAL_REPAIR, AttemptKind.REVIEW_REPAIR} <= kinds
            and len(distinct) >= max(2, self.settings.max_local_repairs_before_escalation)
        )

    def _configuration(self, project: Project):
        policy = project.supervisor_policy
        limits = {
            "max_calls_per_project": min(self.settings.max_calls_per_project, policy.max_calls_per_project),
            "max_input_tokens_per_call": min(self.settings.max_input_tokens_per_call, policy.max_input_tokens_per_call),
            "max_output_tokens_per_call": min(self.settings.max_output_tokens_per_call, policy.max_output_tokens_per_call),
            "max_project_cost_usd": min(self.settings.max_project_cost_usd, policy.max_project_cost_usd),
        }
        settings = SupervisorSettings.model_validate({**self.settings.model_dump(), **limits})
        caps = BudgetCaps(
            max_calls_per_project=settings.max_calls_per_project,
            max_input_tokens_per_call=settings.max_input_tokens_per_call,
            max_output_tokens_per_call=settings.max_output_tokens_per_call,
            max_project_cost_microusd=round(settings.max_project_cost_usd * 1_000_000),
            max_global_cost_microusd_per_day=round(settings.max_global_cost_usd_per_day * 1_000_000),
        )
        price = price_snapshot_from_settings(settings)
        return settings, BudgetGovernor(self.store, caps, price), UsageSettler(self.store, price)

    def _packet(self, project: Project, task: Task, history: tuple[Attempt, ...],
                tree_sha: str, packet_id: UUID, settings: SupervisorSettings) -> EscalationPacket:
        context = build_context_bundle(
            source_revision=project.integration_tip, selection_policy_version="m10-exceptional-metadata-v1",
            task_contract=task.contract, instruction_items=(), file_items=(), diff_items=(),
            test_items=(), previous_attempt_items=(), token_budget=1, estimated_tokens=0,
            omitted_item_hashes=(),
        )
        failures = tuple(FailureSummary(
            failure_class=attempt.failure_class, fingerprint=attempt.failure_fingerprint,
            summary=f"Local {attempt.kind.value} ended with {attempt.failure_class.value}; evidence is hash-bound.",
            bounded_output="",
        ) for attempt in history[-64:] if attempt.status is AttemptStatus.FAILED
            and attempt.failure_class in _ARCHITECTURAL_FAILURES)
        attempts = tuple(AttemptSummary(
            attempt_id=attempt.id, ordinal=attempt.ordinal,
            failure_fingerprint=attempt.failure_fingerprint,
            summary=f"{attempt.kind.value}: {attempt.status.value}; input_manifest_hash={attempt.input_manifest_hash}",
        ) for attempt in history[-64:])
        dependencies = tuple(self.store.get_task(identity) for identity in task.dependency_ids)
        if any(dependency is None or dependency.status is not TaskStatus.INTEGRATED for dependency in dependencies):
            raise SupervisorPolicyError("blocked task has unfinished dependency work")
        from localforge.conductor.guidance import enabled, packet_evidence, observed_failures
        files, review = (), None
        question = ("Does the accepted architecture contradict these distinct, exhausted local failures? "
            "Give bounded advisory reasoning. Any scope, architecture or acceptance change requires operator review.")
        if enabled(project,settings):
            if self.manager is None:
                raise SupervisorPolicyError('verified repair source is unavailable')
            files, evidence, review = packet_evidence(self.manager,self.store,self.state_root,task,history,packet_id)
            failures = tuple(dict((failure.fingerprint,failure) for failure in (
                *(evidence or failures),*observed_failures(self.store,task,history))).values())[:64]
            bounds = json.dumps({'write_scope':list(task.write_scope),
                'required_check_ids':list(task.validation_policy.required_command_ids),
                'acceptance_changes_allowed':False,'additional_tool_access_allowed':False},
                sort_keys=True,separators=(',',':'))
            context = build_context_bundle(source_revision=project.integration_tip,
                selection_policy_version='supervised-repair-bounds-v1',task_contract=task.contract,
                instruction_items=(InstructionItem(source='localforge:supervised-repair-bounds',content=bounds,
                    sha256=hashlib.sha256(bounds.encode()).hexdigest(),priority=0,token_estimate=len(bounds.encode())),),
                file_items=(),diff_items=(),test_items=(),previous_attempt_items=(),
                token_budget=settings.max_input_tokens_per_call,estimated_tokens=len(bounds.encode()),omitted_item_hashes=())
            question = ("Diagnose the demonstrated production-code failure and propose one concrete local repair. "
                "State the defect and correction first. Preserve the existing task contract, acceptance and write scope. "
                "If a scope, policy or acceptance change is required, request operator review instead.")
        return PacketBuilder(max_input_tokens=settings.max_input_tokens_per_call,
            envelope_reserve_tokens=_ENVELOPE_RESERVE, new_uuid=lambda: packet_id).build(
            project_id=project.id, task_id=task.id, trigger=EscalationTrigger.REPEATED_DISTINCT_FAILURES,
            project_objective=project.objective, architecture_version=project.plan_version,
            architecture_hash=project.architecture_hash, task_contract=task.contract,
            acceptance_criteria=task.acceptance_criteria,
            dependency_integrated_shas=tuple(dict.fromkeys(dependency.integrated_sha for dependency in dependencies)),
            source_tree_sha=tree_sha, candidate_sha=task.candidate_sha, affected_files=files, bounded_context=context,
            diff="", failures=failures, attempts=attempts, reviewer_diagnosis=review, question=question,
        )

    def _path(self, kind: str, packet_id: UUID) -> Path:
        return self.state_root / "supervisor-records" / kind / f"{packet_id.hex}.json"

    def _artifact(self, path: Path, *, expected_hash: str | None = None) -> ArtifactRef:
        data, _, digest = read_verified_regular_file(path, trusted_root=self.state_root,
            max_bytes=MAX_RECORD_BYTES, expected_sha256=expected_hash)
        return ArtifactRef(sha256=digest, kind=ArtifactKind.MODEL_OUTPUT,
            relative_path=path.relative_to(self.store.database.state_root).as_posix(),
            byte_length=len(data), retention_class=RetentionClass.AUDIT)

    def _event(self, project, task, attempt, kind, payload):
        self.events.append(EventDraft(event_id=uuid4(), project_id=project.id, task_id=task.id,
            attempt_id=attempt.id, entity_type="task", entity_id=task.id, event_type=kind,
            entity_version=task.version, occurred_at=self.store._now(), payload=payload, redacted=True))

    async def _review(self, project, task, history, source_tree_sha, cancel):
        attempt = history[-1]
        request_key = f"m10-escalation:{project.id.hex}:{task.id.hex}:{attempt.id.hex}"
        packet_id = deterministic_uuid4(request_key.encode())
        existing = self.store.database.fetch_one("SELECT * FROM escalations WHERE id=?", (str(packet_id),))
        call = self.store.get_model_call_by_request_key(request_key)
        if existing or call:
            if existing and existing["state"] == "resolved" and existing["decision_artifact_sha"]:
                path = self._path("decision", packet_id)
                artifact = self._artifact(path, expected_hash=existing["decision_artifact_sha"])
                decision = read_record(path, "supervisor_decision", SupervisorDecision, state_root=self.state_root)
                if self._apply_guidance(project,task,attempt,decision,artifact,request_key):
                    return EscalationOutcome(task_id=task.id,decision_kind=decision.decision_kind,
                        artifact=artifact,operator_review_required=False,reason='local_repair_authorized')
                return EscalationOutcome(task_id=task.id, decision_kind=decision.decision_kind,
                    artifact=artifact, safety_flags=decision.safety_flags, reason="decision_already_recorded")
            return EscalationOutcome(task_id=task.id, reason="prior_supervisor_outcome_fenced")
        unresolved = self.store.database.fetch_one(
            "SELECT id FROM model_calls WHERE project_id=? AND role='supervisor' "
            "AND billing_state IN ('reserved','unknown') LIMIT 1", (str(project.id),),
        )
        if unresolved:
            return EscalationOutcome(task_id=task.id, reason="unknown_billing_outcome")
        settings, governor, settler = self._configuration(project)
        if settings.max_calls_per_project == 0:
            return EscalationOutcome(task_id=task.id, reason="supervisor_budget_disabled")
        if settings.max_input_tokens_per_call <= _ENVELOPE_RESERVE:
            return EscalationOutcome(task_id=task.id, reason="supervisor_input_budget_too_small")
        try:
            packet = self._packet(project, task, history, source_tree_sha, packet_id, settings)
        except (LocalForgeError,OSError,ValueError):
            return EscalationOutcome(task_id=task.id,reason='supervisor_evidence_invalid')
        packet_path = self._path("packet", packet_id)
        write_record(packet_path, "supervisor_packet", packet, state_root=self.state_root)
        packet_artifact = self._artifact(packet_path)
        now = self.store._now().isoformat()
        with self.store.database.transaction() as tx:
            tx.execute("INSERT INTO escalations VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
                str(packet_id), str(project.id), str(task.id), packet.trigger.value,
                packet_artifact.sha256, "in_flight", None, None, 0, now, now,
            ))
        if cancel.cancelled:
            self._finish(packet_id, "denied")
            return EscalationOutcome(task_id=task.id, reason="cancelled_before_supervisor")
        try:
            if self.supervisor_factory:
                supervisor = self.supervisor_factory(settings=settings, governor=governor,
                    settler=settler, events=self.events, run_root=self.state_root / "supervisor")
            else:
                supervisor = CodexSubscriptionSupervisor(settings=settings,
                    transport=CodexExecTransport(settings.codex_command, run_root=self.state_root / "supervisor"),
                    governor=governor, settler=settler, events=self.events)
            result = await asyncio.to_thread(supervisor.decide, project, packet,
                request_key=request_key, automatic=True, attempt_id=attempt.id)
            result = SupervisorResult.model_validate_json(result.model_dump_json())
            decision = result.decision
            if (decision.packet_id != packet_id or decision.source_revision != source_tree_sha
                    or result.response_id != decision.response_id
                    or set(decision.allowed_task_ids) - {task.id}):
                raise SupervisorProtocolError("supervisor decision does not bind supplied evidence")
            path = self._path("decision", packet_id)
            write_record(path, "supervisor_decision", decision, state_root=self.state_root)
            artifact = self._artifact(path)
            self._finish(packet_id, "resolved", response_id=result.response_id, decision_hash=artifact.sha256)
            applied = self._apply_guidance(project,task,attempt,decision,artifact,request_key)
            self._event(project, task, attempt, "supervisor_decision", {
                "decision_kind": decision.decision_kind.value, "response_id": result.response_id,
                "packet_hash": packet.packet_hash, "decision_hash": artifact.sha256,
                "operator_review_required": not applied,
            })
            return EscalationOutcome(called=True, task_id=task.id, decision_kind=decision.decision_kind,
                artifact=artifact, safety_flags=decision.safety_flags, operator_review_required=not applied,
                reason='local_repair_authorized' if applied else 'operator_review_required')
        except Exception:  # noqa: BLE001 - never expose provider exception text
            call = self.store.get_model_call_by_request_key(request_key)
            unknown = call is not None and call.billing_state in {BillingState.UNKNOWN, BillingState.RESERVED}
            durable = self.store.database.fetch_one('SELECT state FROM escalations WHERE id=?',(str(packet_id),))
            if call is not None and call.billing_state is BillingState.SETTLED and durable and durable['state']=='resolved':
                # A committed decision survives a transient application failure.
                # Resume may consume it, but must never repeat its cloud call.
                self._event(project,task,attempt,'supervisor_application_pending',{'packet_hash':packet.packet_hash})
                return EscalationOutcome(called=True,task_id=task.id,reason='decision_application_pending')
            self._finish(packet_id, "unknown" if unknown else "failed")
            code = "unknown_billing_outcome" if unknown else "supervisor_failed"
            self._event(project, task, attempt, "supervisor_failed", {"error_type": code})
            return EscalationOutcome(called=call is not None, task_id=task.id, reason=code)

    def _apply_guidance(self,project,task,attempt,decision,artifact,request_key):
        from localforge.conductor.guidance import authorize, enabled
        if not enabled(project,self.settings) or self.manager is None:
            return False
        saved = read_record(self.store.database.state_root/artifact.relative_path,
            'supervisor_decision',SupervisorDecision,state_root=self.store.database.state_root,
            expected_sha256=artifact.sha256)
        if saved != decision:
            raise SupervisorProtocolError('durable supervisor decision differs from the response')
        packet_path = self._path('packet',decision.packet_id)
        packet_artifact = self._artifact(packet_path)
        packet = read_record(packet_path,'supervisor_packet',EscalationPacket,state_root=self.state_root,
            expected_sha256=packet_artifact.sha256)
        return authorize(self.store,project,task,attempt,packet,decision,settings=self.settings,
            request_key=request_key,packet_artifact=packet_artifact,decision_artifact=artifact)

    def _finish(self, packet_id, state, *, response_id=None, decision_hash=None):
        with self.store.database.transaction() as tx:
            tx.execute("UPDATE escalations SET state=?,response_id=?,decision_artifact_sha=?,"
                       "version=version+1,updated_at=? WHERE id=?", (
                state, response_id, decision_hash, self.store._now().isoformat(), str(packet_id),
            ))
