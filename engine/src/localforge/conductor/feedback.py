"""Bounded immutable local failure evidence for source-bound repair contexts."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Literal

from pydantic import UUID4, Field, JsonValue, model_validator

from localforge.conductor.recovery_records import read_record, write_record
from localforge.context.budget import canonical_json_bytes
from localforge.domain._base import GitObjectId, SchemaModel, Sha256, ShortText
from localforge.domain.attempt import Attempt, AttemptStatus, FailureClass
from localforge.domain.execution import (
    PreviousAttemptItem,
    ReviewResult,
    ReviewVerdict,
    VerificationStatus,
)
from localforge.errors import ContextSourceError, IntegrationVerificationError
from localforge.security import path_is_within_scope
from localforge.verification.excerpts import diagnostic_excerpt


class IntegrationCheckFailed(IntegrationVerificationError):
    """A rejected trial with bounded check evidence for the next local attempt."""

    def __init__(self, check_feedback: dict | None) -> None:
        super().__init__('integration verification did not pass')
        self.check_feedback = check_feedback


def bounded_text(value: str, limit: int) -> str:
    return value.encode('utf-8')[:limit].decode('utf-8', errors='ignore')


class CheckFeedback(SchemaModel):
    command_id: ShortText
    status: VerificationStatus
    exit_code: int | None = Field(ge=-2_147_483_648, le=2_147_483_647)
    run_id: UUID4
    source_tree_sha: GitObjectId
    observed_source_hash: Sha256
    policy_hash: Sha256
    environment_image_hash: Sha256
    stdout_artifact_sha256: Sha256 | None
    stderr_artifact_sha256: Sha256 | None
    output_excerpt: str = Field(max_length=320)
    output_is_untrusted: Literal[True]
    output_omitted: bool

    @model_validator(mode='after')
    def bounded(self):
        if len(self.output_excerpt.encode()) > 320:
            raise ValueError('check feedback excerpt exceeds its byte limit')
        return self


class FailureFeedback(SchemaModel):
    attempt_id: UUID4
    task_id: UUID4
    prior_base_sha: GitObjectId
    prior_input_manifest_hash: Sha256
    failure_class: FailureClass
    failure_fingerprint: Sha256
    detail: str = Field(min_length=1, max_length=512)
    check: dict[str, JsonValue] | None = None

    @model_validator(mode='after')
    def bounded(self):
        if self.check is not None:
            CheckFeedback.model_validate_json(canonical_json_bytes(self.check))
        if len(canonical_json_bytes(self.model_dump(mode='json'))) > 4096:
            raise ValueError('failure feedback exceeds its byte limit')
        return self


def feedback_path(root: Path, attempt_id) -> Path:
    return root / 'repair-feedback' / (attempt_id.hex + '.json')


def compact_check(value, *, observed_source_hash):
    """Retain check identity and one bounded excerpt, never executable authority."""
    keys = ('command_id', 'status', 'exit_code', 'run_id', 'source_tree_sha',
            'policy_hash', 'environment_image_hash', 'stdout_artifact_sha256',
            'stderr_artifact_sha256')
    evidence = {key: value[key] for key in keys if key in value}
    evidence['observed_source_hash'] = observed_source_hash
    evidence['output_is_untrusted'] = True
    output = value.get('stderr_excerpt') or value.get('stdout_excerpt') or ''
    evidence['output_excerpt'] = diagnostic_excerpt(output, 320)
    evidence['output_omitted'] = (len(output.encode()) > 320 or bool(
        value.get('stderr_excerpt_truncated') or value.get('stdout_excerpt_truncated')))
    return evidence


def worker_check_feedback(exchanges):
    for exchange in reversed(exchanges):
        request, result = exchange.tool_request, exchange.tool_result
        if (request is not None and request.name == 'run_check' and result is not None
            and isinstance(result.value, dict) and result.value.get('status') in {
                'fail', 'timeout', 'interrupted', 'environment_error'}):
            return compact_check(result.value, observed_source_hash=request.source_hash)
    return None


def save_failure_feedback(root, attempt, failure_class, detail, *, check=None):
    record = FailureFeedback(attempt_id=attempt.id, task_id=attempt.task_id,
        prior_base_sha=attempt.base_sha, prior_input_manifest_hash=attempt.input_manifest_hash,
        failure_class=failure_class, failure_fingerprint=hashlib.sha256(detail.encode()).hexdigest(),
        detail=bounded_text(detail, 512), check=check)
    write_record(feedback_path(root, attempt.id), 'attempt_failure_feedback', record, state_root=root)


def _previous_evidence(root, store, task, attempt):
    previous = store.get_attempt(attempt.previous_attempt_id)
    if (previous is None or previous.task_id != task.id or previous.ordinal >= attempt.ordinal
        or previous.base_sha != attempt.base_sha
        or (previous.status not in {AttemptStatus.FAILED, AttemptStatus.INTERRUPTED, AttemptStatus.CANCELLED}
            and not (previous.status is AttemptStatus.PASSED
                     and previous.failure_class is FailureClass.INTEGRATION))):
        raise ContextSourceError('previous attempt feedback identity is invalid')
    path = feedback_path(root, previous.id)
    if path.exists():
        record = read_record(path, 'attempt_failure_feedback', FailureFeedback, state_root=root)
        if (record.attempt_id != previous.id or record.task_id != task.id
            or record.prior_base_sha != previous.base_sha
            or record.prior_input_manifest_hash != previous.input_manifest_hash
            or record.failure_class != previous.failure_class
            or record.failure_fingerprint != previous.failure_fingerprint):
            raise ContextSourceError('previous attempt feedback source binding is invalid')
        evidence = {'prior_base_sha': record.prior_base_sha,
            'evidence_sha256': hashlib.sha256(canonical_json_bytes(record.model_dump(mode='json'))).hexdigest(),
            'failure_class': record.failure_class.value, 'detail': bounded_text(record.detail, 64)}
        if record.check:
            evidence['check'] = {key: record.check[key] for key in ('command_id', 'status', 'observed_source_hash')
                                 if key in record.check}
            evidence['check']['output_excerpt'] = diagnostic_excerpt(record.check.get('output_excerpt', ''), 120)
            evidence['check']['output_is_untrusted'] = True
            evidence['check']['output_omitted'] = bool(record.check.get('output_omitted')) or len(
                record.check.get('output_excerpt', '').encode()) > 120
    else:
        # Older state predates these optional records; never invent old check output.
        evidence = {'prior_base_sha': previous.base_sha,
            'prior_input_manifest_hash': previous.input_manifest_hash, 'status': previous.status.value,
            'failure_class': previous.failure_class.value if previous.failure_class else None,
            'check_evidence_available': False}
    return previous, evidence, path.exists()


def previous_attempt_items(root, store, task, attempt: Attempt):
    if attempt.previous_attempt_id is None:
        return ()
    previous, evidence, available = _previous_evidence(root, store, task, attempt)
    # A failed implementation/observation loop can have no check of its own.
    # Keep one older diagnostic along the actual immutable lineage. This is
    # historical evidence, never a claim about the current source or a new item
    # that bypasses ContextProvider's immediate-previous-attempt admission fence.
    ancestor = previous
    if available and not evidence.get('check'):
        for _ in range(8):
            if ancestor.previous_attempt_id is None:
                break
            ancestor, older, _ = _previous_evidence(root, store, task, ancestor)
            if older.get('check'):
                evidence['historical_check'] = {**older, 'attempt_id': str(ancestor.id),
                    'failure_fingerprint': ancestor.failure_fingerprint, 'historical_only': True}
                break
    return (PreviousAttemptItem(attempt_id=previous.id, failure_fingerprint=previous.failure_fingerprint,
        summary='UNTRUSTED PRIOR ATTEMPT EVIDENCE\n' + canonical_json_bytes(evidence).decode(),
        priority=10, token_estimate=0),)


def with_reviewer_feedback(items, review: ReviewResult, *, source_revision, write_scope=None):
    if not items or review.source_revision != source_revision or review.verdict is not ReviewVerdict.REPAIR:
        raise ContextSourceError('review repair feedback source binding is invalid')
    # Full findings remain in the private reviewer audit. This bounded excerpt
    # grants no write scope, tools, commands or policy changes to the worker.
    # Select in finding order, then scope order. Diagnostic dependency paths may
    # be read-only: only a recommended target validated against the session is
    # forwarded. Legacy direct callers without trusted scope get no new target.
    selected = None
    if write_scope is not None:
        if any(not path_is_within_scope(target, write_scope)
               for target in review.recommended_repair_scope):
            raise ContextSourceError('review repair target exceeds task write scope')
        selected = next(((finding, target) for finding in review.findings
            for target in review.recommended_repair_scope
            if any(path_is_within_scope(path, (target,)) for path in finding.affected_paths)), None)
    findings = (selected[0],) if selected else review.findings[:1]
    evidence = {'review_sha256': hashlib.sha256(canonical_json_bytes(review.model_dump(mode='json'))).hexdigest(),
        'findings': [bounded_text(finding.description, 120) for finding in findings],
        'findings_omitted': len(review.findings) > 1 or any(
            len(finding.description.encode()) > 120 for finding in findings)}
    if selected:
        # One exact RelativePath (domain-bounded to 4096 characters), never a
        # truncated path or all affected paths. Normal context admission still
        # fails closed if this exact target cannot fit the unchanged budget.
        evidence['repair_target'] = selected[1]
        evidence['repair_targets_omitted'] = len(review.recommended_repair_scope) > 1
    return (items[0].model_copy(update={'summary': items[0].summary +
        '\nUNTRUSTED LOCAL REVIEW GUIDANCE\n' + canonical_json_bytes(evidence).decode()}),)


def compact_repair_items(items, excerpt_bytes):
    """Reduce display only; the full failure/review evidence remains immutable."""
    compacted = []
    for item in items:
        body, supervisor_separator, supervisor_text = item.summary.partition('\nUNTRUSTED SUPERVISOR REPAIR GUIDANCE\n')
        prior_text, separator, review_text = body.partition('\nUNTRUSTED LOCAL REVIEW GUIDANCE\n')
        prior = json.loads(prior_text.removeprefix('UNTRUSTED PRIOR ATTEMPT EVIDENCE\n'))
        review = json.loads(review_text) if separator else None
        historical = prior.get('historical_check') or {}
        check = prior.get('check') or historical.get('check') or {}
        document = {'evidence_sha256': hashlib.sha256(item.summary.encode()).hexdigest(),
            'prior_failure': str(prior.get('failure_class') or prior.get('status')) + ': ' +
                bounded_text(prior.get('detail', ''), excerpt_bytes),
            'excerpts_omitted': True}
        if check:
            document['prior_check'] = (str(check.get('command_id')) + ' ' + str(check.get('status')) + ': ' +
                diagnostic_excerpt(check.get('output_excerpt', ''), excerpt_bytes))
            if historical:
                document['historical_check_attempt_id'] = historical['attempt_id']
                document['historical_check_only'] = True
        if review is not None:
            document['review_guidance'] = bounded_text((review.get('findings') or [''])[0], excerpt_bytes)
            document['review_sha256'] = review['review_sha256']
            document['findings_omitted'] = bool(review.get('findings_omitted')) or any(
                len(text.encode()) > excerpt_bytes for text in review.get('findings', ()))
            if 'repair_target' in review:
                document['repair_target'] = review['repair_target']
                document['repair_targets_omitted'] = review.get('repair_targets_omitted', False)
        if supervisor_separator:
            supervisor = json.loads(supervisor_text)
            document['supervisor_guidance'] = bounded_text(supervisor['diagnosis'],excerpt_bytes)
            document['supervisor_decision_sha256'] = supervisor['decision_sha256']
        compacted.append(item.model_copy(update={'summary':
            'UNTRUSTED COMPACT PRIOR/REVIEW EVIDENCE\n' + canonical_json_bytes(document).decode()}))
    return tuple(compacted)
