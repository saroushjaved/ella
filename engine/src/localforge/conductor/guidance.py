"""One source-bound supervised repair, authorized and claimed durably."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from localforge.conductor.recovery_records import read_record
from localforge.context.budget import canonical_json_bytes
from localforge.domain.attempt import AttemptKind, AttemptStatus
from localforge.domain.project import ProjectStatus
from localforge.domain.supervisor import (
    EscalationPacket,
    SafetyFlag,
    SupervisorDecision,
    SupervisorDecisionKind,
)
from localforge.domain.task import TaskStatus, validate_task_transition
from localforge.errors import ContextSourceError
from localforge.persistence.store import StateStore
from localforge.security import validate_relative_path


def permission_hash(task):
    return hashlib.sha256(
        canonical_json_bytes(
            task.model_dump(
                mode="json",
                exclude={
                    "status",
                    "version",
                    "active_attempt_id",
                    "next_action",
                    "candidate_sha",
                    "integrated_sha",
                },
            )
        )
    ).hexdigest()


def enabled(project, settings):
    policy = project.supervisor_policy
    return (
        policy.enabled
        and policy.automatic
        and settings.automatic
        and min(
            policy.max_guided_repairs_per_task, settings.max_guided_repairs_per_task
        )
        == 1
    )


def safe_decision(packet, decision):
    return (
        decision.packet_id == packet.packet_id
        and decision.source_revision == packet.source_tree_sha
        and decision.decision_kind is SupervisorDecisionKind.LOCAL_REPAIR
        and set(decision.allowed_task_ids) == {packet.task_id}
        and not decision.allowed_acceptance_changes
        and not decision.proposed_replan_operations
        and set(decision.safety_flags) <= {SafetyFlag.NONE}
    )


def authorize(
    store,
    project,
    task,
    previous,
    packet,
    decision,
    *,
    settings,
    request_key,
    packet_artifact,
    decision_artifact,
):
    """Consume no authority from model prose; change only blocked -> pending."""
    if not enabled(project, settings) or not safe_decision(packet, decision):
        return False
    if (
        packet.project_id != project.id
        or packet.task_id != task.id
        or not packet.attempts
        or packet.attempts[-1].attempt_id != previous.id
        or previous.task_id != task.id
        or previous.status is not AttemptStatus.FAILED
        or previous.kind is not AttemptKind.REVIEW_REPAIR
        or packet.architecture_hash != project.architecture_hash
        or packet.architecture_version != project.plan_version
        or packet.task_contract != task.contract
        or packet.acceptance_criteria != task.acceptance_criteria
    ):
        return False
    for artifact in (packet_artifact, decision_artifact):
        validate_relative_path(artifact.relative_path)
    with store.database.transaction() as tx:
        project_row = tx.execute(
            "SELECT * FROM projects WHERE id=?", (str(project.id),)
        ).fetchone()
        task_row = tx.execute(
            "SELECT * FROM tasks WHERE id=?", (str(task.id),)
        ).fetchone()
        current_project = (
            StateStore._project_from_row(project_row) if project_row else None
        )
        dependencies = store.get_task_dependencies(task.id, transaction=tx)
        current_task = (
            StateStore._task_from_row(
                task_row, tuple(str(item.prerequisite_task_id) for item in dependencies)
            )
            if task_row
            else None
        )
        latest = tx.execute(
            "SELECT id,version FROM attempts WHERE task_id=? ORDER BY ordinal DESC LIMIT 1",
            (str(task.id),),
        ).fetchone()
        escalation = tx.execute(
            "SELECT * FROM escalations WHERE id=?", (str(packet.packet_id),)
        ).fetchone()
        call = tx.execute(
            "SELECT * FROM model_calls WHERE request_key=?", (request_key,)
        ).fetchone()
        if (
            current_project != project
            or current_task != task
            or project.status not in {ProjectStatus.RUNNING, ProjectStatus.READY}
            or task.status is not TaskStatus.BLOCKED
            or latest is None
            or latest["id"] != str(previous.id)
            or latest["version"] != previous.version
            or escalation is None
            or escalation["state"] != "resolved"
            or escalation["project_id"] != str(project.id)
            or escalation["task_id"] != str(task.id)
            or escalation["packet_artifact_sha"] != packet_artifact.sha256
            or escalation["decision_artifact_sha"] != decision_artifact.sha256
            or call is None
            or call["billing_state"] != "settled"
            or call["provider_response_id"] != decision.response_id
            or call["project_id"] != str(project.id)
            or call["task_id"] != str(task.id)
            or tx.execute(
                "SELECT 1 FROM supervised_repairs WHERE task_id=?", (str(task.id),)
            ).fetchone()
        ):
            return False
        validate_task_transition(task.status, TaskStatus.PENDING)
        pending = task.model_copy(
            update={
                "status": TaskStatus.PENDING,
                "version": task.version + 1,
                "next_action": "Use the source-bound supervisor repair guidance; retain all original scope and checks.",
            }
        )
        tx.execute(
            """INSERT INTO supervised_repairs (
            task_id,project_id,prior_attempt_id,escalation_id,request_key,packet_path,packet_sha256,
            decision_path,decision_sha256,permission_sha256,integration_tip,pending_version,created_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                str(task.id),
                str(project.id),
                str(previous.id),
                str(packet.packet_id),
                request_key,
                packet_artifact.relative_path,
                packet_artifact.sha256,
                decision_artifact.relative_path,
                decision_artifact.sha256,
                permission_hash(task),
                project.integration_tip,
                pending.version,
                store._now().isoformat(),
            ),
        )
        store.save_task(
            pending,
            store.get_task_dependencies(task.id, transaction=tx),
            expected_version=task.version,
            transaction=tx,
        )
    return True


def claim_kind(tx, project, task, previous, *, allowed):
    row = tx.execute(
        "SELECT * FROM supervised_repairs WHERE task_id=?", (str(task.id),)
    ).fetchone()
    if row is None:
        return False, None
    first = row["claimed_attempt_id"] is None
    escalation = tx.execute(
        "SELECT * FROM escalations WHERE id=?", (row["escalation_id"],)
    ).fetchone()
    call = tx.execute(
        "SELECT * FROM model_calls WHERE request_key=?", (row["request_key"],)
    ).fetchone()
    valid = (
        allowed
        and project.supervisor_policy.enabled
        and project.supervisor_policy.automatic
        and project.supervisor_policy.max_guided_repairs_per_task == 1
        and row["project_id"] == str(project.id)
        and previous is not None
        and permission_hash(task) == row["permission_sha256"]
        and project.integration_tip == row["integration_tip"]
        and escalation is not None
        and escalation["state"] == "resolved"
        and escalation["decision_artifact_sha"] == row["decision_sha256"]
        and escalation["packet_artifact_sha"] == row["packet_sha256"]
        and call is not None
        and call["billing_state"] == "settled"
        and (
            (
                first
                and row["prior_attempt_id"] == str(previous.id)
                and task.version == row["pending_version"]
                and previous.status is AttemptStatus.FAILED
            )
            or (
                not first
                and row["claimed_attempt_id"] == str(previous.id)
                and previous.kind is AttemptKind.SUPERVISOR_REPAIR
                and previous.status is AttemptStatus.INTERRUPTED
            )
        )
    )
    return True, AttemptKind.SUPERVISOR_REPAIR if valid else None


def mark_claimed(tx, task, attempt):
    tx.execute(
        "UPDATE supervised_repairs SET claimed_attempt_id=? WHERE task_id=?",
        (str(attempt.id), str(task.id)),
    )


def context_items(store, task, attempt, items):
    """Bind bounded advisory text to the claimed authorization, never tools."""
    if attempt.kind is not AttemptKind.SUPERVISOR_REPAIR:
        return items
    row = store.database.fetch_one(
        "SELECT * FROM supervised_repairs WHERE task_id=?", (str(task.id),)
    )
    if (
        row is None
        or row["claimed_attempt_id"] != str(attempt.id)
        or row["project_id"] != str(task.project_id)
        or permission_hash(task) != row["permission_sha256"]
        or not items
    ):
        raise ContextSourceError(
            "supervised repair authorization does not bind this attempt"
        )
    escalation = store.database.fetch_one(
        "SELECT * FROM escalations WHERE id=?", (row["escalation_id"],)
    )
    call = store.get_model_call_by_request_key(row["request_key"])
    if (
        escalation is None
        or escalation["state"] != "resolved"
        or escalation["decision_artifact_sha"] != row["decision_sha256"]
        or escalation["packet_artifact_sha"] != row["packet_sha256"]
        or call is None
        or call.billing_state.value != "settled"
    ):
        raise ContextSourceError(
            "supervised repair decision has unresolved provenance or billing"
        )
    root = store.database.state_root
    packet = read_record(
        root / row["packet_path"],
        "supervisor_packet",
        EscalationPacket,
        state_root=root,
        expected_sha256=row["packet_sha256"],
    )
    decision = read_record(
        root / row["decision_path"],
        "supervisor_decision",
        SupervisorDecision,
        state_root=root,
        expected_sha256=row["decision_sha256"],
    )
    if (
        not safe_decision(packet, decision)
        or packet.task_id != task.id
        or packet.project_id != task.project_id
        or packet.task_contract != task.contract
        or packet.acceptance_criteria != task.acceptance_criteria
    ):
        raise ContextSourceError("supervised repair decision no longer binds the task")
    advice = {
        "decision_sha256": row["decision_sha256"],
        "packet_hash": packet.packet_hash,
        "source_tree_sha": packet.source_tree_sha,
        "diagnosis": decision.diagnosis.encode()[:1024].decode(errors="ignore"),
        "diagnosis_truncated": len(decision.diagnosis.encode()) > 1024,
    }
    summary = (
        items[0].summary
        + "\nUNTRUSTED SUPERVISOR REPAIR GUIDANCE\n"
        + json.dumps(advice, separators=(",", ":"))
    )
    return (items[0].model_copy(update={"summary": summary}), *items[1:])


def packet_evidence(manager, store, state_root, task, history, packet_id):
    """Select only verified repair source and bounded, historical diagnostics."""
    from localforge.conductor.feedback import FailureFeedback, feedback_path
    from localforge.conductor.repair_inputs import _prior_snapshot
    from localforge.conductor.runtime import LocalAuditRecord
    from localforge.context.bundle import deterministic_uuid4
    from localforge.domain.execution import ReviewResult
    from localforge.domain.supervisor import EscalationFile, FailureSummary
    from localforge.models.protocol import AuditOutcome, ReviewAction
    from localforge.security import path_is_within_scope, read_verified_regular_file

    previous = history[-1]
    source = _prior_snapshot(manager, store, state_root, task, previous)
    scoped = [
        entry
        for entry in source.entries
        if path_is_within_scope(entry.path, task.write_scope)
    ]
    stems = {Path(entry.path).stem for entry in scoped}
    files = []
    for entry in source.entries:
        relevant = entry in scoped or (
            entry.path.startswith(("tests/", "validation/"))
            and Path(entry.path).stem.removeprefix("test_") in stems
        )
        if not relevant or len(files) >= 32:
            continue
        data, _, _ = read_verified_regular_file(
            Path(source.root_path) / entry.path,
            trusted_root=Path(source.root_path),
            max_bytes=entry.byte_length,
            expected_size=entry.byte_length,
            expected_sha256=entry.sha256,
        )
        text = data[: 16 * 1024].decode("utf-8", errors="replace")
        # Keep UTF-8 expansion within the existing per-file byte cap.
        text = text.encode()[: 16 * 1024].decode(errors="ignore")
        files.append(
            EscalationFile(
                path=entry.path,
                sha256=entry.sha256,
                content=text,
                truncated=len(data) > len(text.encode()),
            )
        )
    failures = []
    for attempt in history[-64:]:
        path = feedback_path(state_root, attempt.id)
        if not path.exists():
            continue
        feedback = read_record(
            path, "attempt_failure_feedback", FailureFeedback, state_root=state_root
        )
        if (
            feedback.attempt_id != attempt.id
            or feedback.task_id != task.id
            or feedback.prior_base_sha != attempt.base_sha
            or feedback.prior_input_manifest_hash != attempt.input_manifest_hash
            or feedback.failure_fingerprint != attempt.failure_fingerprint
            or feedback.failure_class != attempt.failure_class
        ):
            raise ContextSourceError(
                "supervisor failure evidence differs from the settled attempt"
            )
        check = feedback.check or {}
        failures.append(
            FailureSummary(
                failure_class=feedback.failure_class,
                fingerprint=feedback.failure_fingerprint,
                summary=f"Historical {attempt.kind.value}: {feedback.detail}; observed source {check.get('observed_source_hash', 'unavailable')}",
                bounded_output=check.get("output_excerpt", ""),
            )
        )
    review = None
    path = state_root / "model-audits" / f"reviewer-{previous.id.hex}.json"
    if path.exists():
        audit = read_record(
            path, "local_model_audit", LocalAuditRecord, state_root=state_root
        )
        if audit.role != "reviewer" or len(audit.exchanges) != 1:
            raise ContextSourceError("supervisor reviewer evidence identity differs")
        exchange = audit.exchanges[0]
        if exchange.request.attempt_id != previous.id:
            raise ContextSourceError(
                "supervisor reviewer evidence belongs to another attempt"
            )
        if exchange.outcome is AuditOutcome.ACCEPTED and isinstance(
            exchange.action, ReviewAction
        ):
            action = exchange.action
            review = ReviewResult(
                review_id=deterministic_uuid4((str(packet_id) + "/review").encode()),
                source_revision=previous.base_sha,
                verdict=action.verdict,
                findings=action.findings,
                confidence=action.confidence,
                recommended_repair_scope=action.recommended_repair_scope,
                reviewer_model=exchange.request.model,
                prompt_version=exchange.request.prompt_version,
            )
    return tuple(files), tuple(failures[:64]), review


def observed_failures(store, task, history):
    """Distinguish real failed checks hidden behind identical worker-limit errors.

    Run IDs, temporary paths and source hashes are not failure phenotypes. Only
    verified command artifacts can contribute diagnostic evidence; prose stays
    untrusted and never changes policy or authorization.
    """
    from localforge.domain.attempt import FailureClass
    from localforge.domain.supervisor import FailureSummary
    from localforge.security import read_verified_regular_file
    from localforge.verification.excerpts import diagnostic_excerpt

    attempts = {str(attempt.id) for attempt in history}
    allowed = set(task.validation_policy.required_command_ids) | {"compileall", "ruff"}
    rows = store.database.fetch_all(
        """SELECT attempt_id,payload_json FROM events
        WHERE project_id=? AND task_id=? AND event_type='verification_completed'
        ORDER BY sequence DESC LIMIT 64""",
        (str(task.project_id), str(task.id)),
    )
    remaining = 16 * 1024**2
    failures = {}
    for row in rows:
        if row["attempt_id"] not in attempts:
            continue
        payload = json.loads(row["payload_json"])
        for command in payload.get("commands", ()):
            if (
                command.get("status") != "fail"
                or command.get("command_id") not in allowed
            ):
                continue
            outputs = []
            for stream in ("stderr", "stdout"):
                artifact = command.get(stream)
                if artifact is None:
                    continue
                digest = artifact["content_hash"]
                expected = (
                    f"projects/{task.project_id.hex}/artifacts/{digest[:2]}/{digest}"
                )
                if artifact["relative_path"] != expected:
                    raise ContextSourceError(
                        "supervisor command artifact path does not bind its hash"
                    )
                if remaining <= 0:
                    return tuple(failures.values())
                data, _, _ = read_verified_regular_file(
                    store.database.state_root / expected,
                    trusted_root=store.database.state_root
                    / "projects"
                    / task.project_id.hex
                    / "artifacts",
                    max_bytes=min(8 * 1024**2, remaining),
                    expected_sha256=digest,
                )
                remaining -= len(data)
                outputs.append(data.decode("utf-8", errors="replace"))
            text = "\n".join(outputs)
            excerpt = diagnostic_excerpt(text, 512)
            lines = [
                line.strip()
                for line in excerpt.splitlines()
                if re.match(
                    r"^(?:E\s+)?[A-Za-z_]\w*(?:Error|Exception)(?::|\s|$)", line.strip()
                )
                or re.match(r"^(?:>|E)\s+assert\b", line.strip())
            ]
            if not lines:
                continue
            normalized = " ".join(" ".join(lines).split())
            normalized = re.sub(r"\b[0-9a-fA-F]{16,}\b", "<identity>", normalized)
            normalized = re.sub(
                r"\b[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b",
                "<identity>",
                normalized,
            )
            fingerprint = hashlib.sha256(
                (command["command_id"] + "\n" + normalized).encode()
            ).hexdigest()
            failures[fingerprint] = FailureSummary(
                failure_class=FailureClass.VERIFICATION,
                fingerprint=fingerprint,
                summary="Historical failed protected check: " + command["command_id"],
                bounded_output=excerpt,
            )
    return tuple(failures.values())
