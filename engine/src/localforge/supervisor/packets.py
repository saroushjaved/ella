"""Deterministic redaction and bounding for supervisor escalation packets."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Iterable
from uuid import UUID, uuid4

from localforge.context.budget import canonical_json_bytes, estimate_json_tokens
from localforge.context.bundle import build_context_bundle, item_hash
from localforge.domain.execution import (
    ContextBundle,
    DiffItem,
    FileItem,
    InstructionItem,
    PreviousAttemptItem,
    TestItem,
)
from localforge.domain.supervisor import (
    MAX_ESCALATION_DIFF_BYTES,
    MAX_ESCALATION_FAILURE_BYTES,
    MAX_ESCALATION_FILE_BYTES,
    AttemptSummary,
    EscalationFile,
    EscalationPacket,
    EscalationTrigger,
    FailureSummary,
    RedactionMetadata,
    ReviewResult,
)
from localforge.domain.task import AcceptanceCriterion, TaskContract
from localforge.errors import SupervisorProtocolError

REDACTION_RULE_VERSION = "m9-secrets-v1"
_SECRET_PATTERNS = (
    re.compile(r"(?i)(api[_-]?key|password|secret|token)(\s*[:=]\s*)[^\s,;]+"),
    re.compile(r"\b(?:sk|gh[opusr])-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"-----BEGIN [^-]+-----.*?-----END [^-]+-----", re.DOTALL),
)


def _sha(value: str | bytes) -> str:
    data = value.encode("utf-8") if isinstance(value, str) else value
    return hashlib.sha256(data).hexdigest()


def _bounded(value: str, maximum: int, omitted: list[str]) -> tuple[str, bool]:
    encoded = value.encode("utf-8")
    if len(encoded) <= maximum:
        return value, False
    digest = _sha(encoded)
    omitted.append(digest)
    marker = f"\n[TRUNCATED sha256={digest}]".encode()
    kept = encoded[: max(0, maximum - len(marker))]
    while True:
        try:
            prefix = kept.decode("utf-8")
            break
        except UnicodeDecodeError as exc:
            kept = kept[: exc.start]
    return prefix + marker.decode(), True


class _Redactor:
    def __init__(self) -> None:
        self.count = 0

    def text(self, value: str) -> str:
        result = value
        for pattern in _SECRET_PATTERNS:
            def replace(match: re.Match[str]) -> str:
                self.count += 1
                if match.lastindex and match.lastindex >= 2:
                    return f"{match.group(1)}{match.group(2)}[REDACTED]"
                return "[REDACTED]"

            result = pattern.sub(replace, result)
        return result


class PacketBuilder:
    """Build one immutable packet whose rendered input fits a hard cap."""

    def __init__(
        self,
        *,
        max_input_tokens: int = 20_000,
        envelope_reserve_tokens: int = 3_500,
        new_uuid: Callable[[], UUID] = uuid4,
    ) -> None:
        if max_input_tokens <= envelope_reserve_tokens:
            raise ValueError("packet limit must exceed the response-envelope reserve")
        self.max_packet_tokens = max_input_tokens - envelope_reserve_tokens
        self._new_uuid = new_uuid

    def build(
        self,
        *,
        project_id: UUID,
        task_id: UUID,
        trigger: EscalationTrigger,
        project_objective: str,
        architecture_version: int,
        architecture_hash: str,
        task_contract: TaskContract,
        acceptance_criteria: tuple[AcceptanceCriterion, ...],
        dependency_integrated_shas: tuple[str, ...],
        source_tree_sha: str,
        candidate_sha: str | None,
        affected_files: Iterable[EscalationFile],
        bounded_context: ContextBundle,
        diff: str,
        failures: Iterable[FailureSummary],
        attempts: Iterable[AttemptSummary],
        reviewer_diagnosis: ReviewResult | None,
        question: str,
    ) -> EscalationPacket:
        redactor = _Redactor()
        omitted: list[str] = []
        files: list[EscalationFile] = []
        for index, source in enumerate(affected_files):
            if index >= 32:
                omitted.append(_sha(canonical_json_bytes(source.model_dump(mode="json"))))
                continue
            content, truncated = _bounded(
                redactor.text(source.content), MAX_ESCALATION_FILE_BYTES, omitted
            )
            files.append(source.model_copy(update={
                "content": content,
                "redacted": source.redacted or content != source.content,
                "truncated": source.truncated or truncated,
            }))
        bounded_diff, diff_truncated = _bounded(
            redactor.text(diff), MAX_ESCALATION_DIFF_BYTES, omitted
        )
        failure_items: list[FailureSummary] = []
        remaining = MAX_ESCALATION_FAILURE_BYTES
        for source in failures:
            if remaining <= 0:
                omitted.append(_sha(canonical_json_bytes(source.model_dump(mode="json"))))
                continue
            output, _ = _bounded(redactor.text(source.bounded_output), remaining, omitted)
            remaining -= len(output.encode("utf-8"))
            failure_items.append(source.model_copy(update={
                "summary": redactor.text(source.summary),
                "bounded_output": output,
            }))
        context = self._redact_context(bounded_context, redactor)
        clean_project_objective = redactor.text(project_objective)
        clean_question = redactor.text(question)
        clean_contract = task_contract.model_copy(update={
            "objective": redactor.text(task_contract.objective),
            "constraints": tuple(redactor.text(item) for item in task_contract.constraints),
            "expected_output": redactor.text(task_contract.expected_output),
        })
        clean_acceptance = tuple(item.model_copy(update={
            "description": redactor.text(item.description),
        }) for item in acceptance_criteria)
        clean_attempts = tuple(item.model_copy(update={
            "summary": redactor.text(item.summary),
        }) for item in attempts)[:64]
        clean_review = reviewer_diagnosis
        if clean_review is not None:
            clean_review = clean_review.model_copy(update={
                "findings": tuple(finding.model_copy(update={
                    "description": redactor.text(finding.description),
                }) for finding in clean_review.findings),
            })
        packet_id = self._new_uuid()

        def create() -> EscalationPacket:
            body = {
                "packet_version": 1,
                "packet_id": packet_id,
                "project_id": project_id,
                "task_id": task_id,
                "trigger": trigger,
                "project_objective": clean_project_objective,
                "architecture_version": architecture_version,
                "architecture_hash": architecture_hash,
                "task_contract": clean_contract,
                "acceptance_criteria": clean_acceptance,
                "dependency_integrated_shas": dependency_integrated_shas,
                "source_tree_sha": source_tree_sha,
                "candidate_sha": candidate_sha,
                "affected_files": tuple(files),
                "bounded_context": context,
                "diff": bounded_diff,
                "failures": tuple(failure_items),
                "attempts": clean_attempts,
                "reviewer_diagnosis": clean_review,
                "question": clean_question,
                "redaction": RedactionMetadata(
                    applied=redactor.count > 0,
                    rule_version=REDACTION_RULE_VERSION,
                    redacted_item_count=redactor.count,
                    truncated=bool(omitted) or diff_truncated,
                    omitted_hashes=tuple(dict.fromkeys(omitted)),
                ),
            }
            digest = _sha(canonical_json_bytes(EscalationPacket.model_validate({
                **body, "packet_hash": "0" * 64,
            }).model_dump(mode="json", exclude={"packet_hash"})))
            return EscalationPacket.model_validate({**body, "packet_hash": digest})

        packet = create()
        while estimate_json_tokens(packet.model_dump(mode="json")) > self.max_packet_tokens:
            if files:
                omitted.append(_sha(canonical_json_bytes(files.pop().model_dump(mode="json"))))
            elif failure_items:
                omitted.append(_sha(canonical_json_bytes(failure_items.pop().model_dump(mode="json"))))
            elif context.file_items or context.diff_items or context.test_items or context.previous_attempt_items:
                context = self._drop_context_item(context, omitted)
            elif bounded_diff:
                omitted.append(_sha(bounded_diff))
                bounded_diff = ""
            else:
                raise SupervisorProtocolError("required escalation metadata exceeds input cap")
            packet = create()
        return packet

    @staticmethod
    def _redact_context(bundle: ContextBundle, redactor: _Redactor) -> ContextBundle:
        contract = bundle.task_contract.model_copy(update={
            "objective": redactor.text(bundle.task_contract.objective),
            "constraints": tuple(
                redactor.text(item) for item in bundle.task_contract.constraints
            ),
            "expected_output": redactor.text(bundle.task_contract.expected_output),
        })
        instructions = tuple(item.model_copy(update={"content": redactor.text(item.content)})
                             for item in bundle.instruction_items)
        files = tuple(item.model_copy(update={"content": redactor.text(item.content)})
                      for item in bundle.file_items)
        diffs = tuple(item.model_copy(update={"content": redactor.text(item.content)})
                      for item in bundle.diff_items)
        tests = tuple(item.model_copy(update={"summary": redactor.text(item.summary)})
                      for item in bundle.test_items)
        previous = tuple(item.model_copy(update={"summary": redactor.text(item.summary)})
                         for item in bundle.previous_attempt_items)
        return build_context_bundle(
            source_revision=bundle.source_revision,
            selection_policy_version=bundle.selection_policy_version,
            task_contract=contract,
            instruction_items=instructions,
            file_items=files,
            diff_items=diffs,
            test_items=tests,
            previous_attempt_items=previous,
            token_budget=bundle.token_budget,
            estimated_tokens=min(bundle.estimated_tokens, bundle.token_budget),
            omitted_item_hashes=bundle.omitted_item_hashes,
        )

    @staticmethod
    def _drop_context_item(bundle: ContextBundle, omitted: list[str]) -> ContextBundle:
        groups: list[list[InstructionItem | FileItem | DiffItem | TestItem | PreviousAttemptItem]] = [
            list(bundle.file_items), list(bundle.diff_items), list(bundle.test_items),
            list(bundle.previous_attempt_items), list(bundle.instruction_items),
        ]
        for group in groups:
            if group:
                removed = group.pop()
                omitted.append(item_hash(removed))
                break
        all_omitted = tuple(dict.fromkeys((*bundle.omitted_item_hashes, item_hash(removed))))
        return build_context_bundle(
            source_revision=bundle.source_revision,
            selection_policy_version=bundle.selection_policy_version,
            task_contract=bundle.task_contract,
            instruction_items=groups[4], file_items=groups[0], diff_items=groups[1],
            test_items=groups[2], previous_attempt_items=groups[3],
            token_budget=bundle.token_budget,
            estimated_tokens=min(
                bundle.token_budget,
                sum(item.token_estimate for group in groups for item in group),
            ),
            omitted_item_hashes=all_omitted,
        )
