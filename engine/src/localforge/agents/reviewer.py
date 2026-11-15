"""Single-turn structured local reviewer with source and session fencing."""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID, uuid4

from localforge.agents.prompts import (
    REVIEWER_PROMPT_VERSION,
    estimate_request_tokens,
    reviewer_messages,
)
from localforge.context import bundle_hash_is_valid
from localforge.domain._base import SchemaModel
from localforge.domain.execution import ContextBundle, ReviewResult, VerificationResult
from localforge.errors import (
    ActionValidationError,
    PathSecurityError,
    InferenceCancelledError,
    ProviderHealthError,
    ProviderProtocolError,
    ProviderTimeoutError,
    WorkerLimitError,
)
from localforge.models.protocol import (
    AuditOutcome,
    CancellationToken,
    FinishReason,
    InferenceProvider,
    ModelExchangeAudit,
    ModelRequest,
    ModelResponse,
    ModelRole,
    ProviderHealthStatus,
    await_with_cancel,
    model_hash,
    parse_review_action,
    review_action_schema,
)
from localforge.security import path_is_within_scope, validate_relative_path
from localforge.tools import ToolSession


class ReviewerOutcome(SchemaModel):
    review: ReviewResult
    exchange: ModelExchangeAudit


class Reviewer:
    def __init__(
        self,
        *,
        provider: InferenceProvider,
        tool_session: ToolSession,
        context: ContextBundle,
        provider_name: str,
        model: str,
        max_input_tokens: int,
        max_output_tokens: int = 1024,
        temperature: float = 0.0,
        request_timeout_seconds: float = 300.0,
        prompt_version: str = REVIEWER_PROMPT_VERSION,
        uuid_factory: Callable[[], UUID] = uuid4,
    ) -> None:
        if not bundle_hash_is_valid(context):
            raise ValueError("review context bundle hash is invalid")
        if context.source_revision != tool_session.source_revision:
            raise ValueError("review context revision does not match the tool session")
        if context.estimated_tokens > max_input_tokens:
            raise WorkerLimitError("review context exceeds the input limit")
        if not 1 <= max_output_tokens <= 100_000:
            raise ValueError("review output limit is outside policy")
        if not 0 < request_timeout_seconds <= 3600:
            raise ValueError("review timeout is outside policy")
        self.provider = provider
        self.tool_session = tool_session
        self.context = context
        self.provider_name = provider_name
        self.model = model
        self.max_input_tokens = max_input_tokens
        self.max_output_tokens = max_output_tokens
        from localforge.models.protocol import sampling_temperature
        self.temperature = sampling_temperature(temperature)
        self.request_timeout_seconds = request_timeout_seconds
        self.prompt_version = prompt_version
        self.uuid_factory = uuid_factory
        self._audit: ModelExchangeAudit | None = None

    @property
    def audit_record(self) -> ModelExchangeAudit | None:
        return self._audit

    async def review(
        self,
        *,
        worker_summary: str,
        verification: VerificationResult | None,
        cancel: CancellationToken,
    ) -> ReviewerOutcome:
        if self._audit is not None:
            raise RuntimeError("a Reviewer instance can run only once")
        if not worker_summary.strip() or len(worker_summary) > 16_384:
            raise ValueError("worker summary must be 1..16384 nonblank characters")
        await self._require_health(cancel)
        messages = reviewer_messages(
            self.context,
            worker_summary=worker_summary,
            verification=verification,
        )
        schema = review_action_schema()
        # Grammar choices come from the verified session, never reviewer text.
        # The independent parser and repair-scope guard remain authoritative.
        schema['properties']['recommended_repair_scope']['items']['enum'] = list(self.tool_session.write_scope)
        known_paths = {entry.path for entry in self.tool_session.baseline_manifest.entries}
        known_paths.update(self.tool_session.write_scope)
        schema['$defs']['ReviewFinding']['properties']['affected_paths']['items']['enum'] = sorted(known_paths)
        repair_review = bool(self.context.previous_attempt_items)
        if repair_review:
            schema['properties']['verdict'] = {'type': 'string', 'const': 'repair'}
            schema['properties']['findings']['minItems'] = 1
            schema['properties']['reasoning'] = {'type':'string', 'minLength':1, 'maxLength':512}
            schema['properties']['recommended_repair_scope']['minItems'] = 1
            schema['required'] = [*schema.get('required', ()), 'findings', 'reasoning',
                                  'recommended_repair_scope']
        estimated = estimate_request_tokens(messages, schema)
        if estimated > self.max_input_tokens:
            raise WorkerLimitError("review request exceeds the input limit")
        request = ModelRequest(
            call_id=self._new_uuid4(),
            operation_id=self.tool_session.operation_id,
            session_id=self.tool_session.session_id,
            attempt_id=self.tool_session.attempt_id,
            role=ModelRole.REVIEWER,
            provider=self.provider_name,
            model=self.model,
            source_hash=self.tool_session.current_source_hash,
            context_hash=self.context.bundle_hash,
            prompt_version=self.prompt_version,
            messages=messages,
            response_schema=schema,
            estimated_input_tokens=estimated,
            max_input_tokens=self.max_input_tokens,
            max_output_tokens=self.max_output_tokens,
            temperature=self.temperature,
            timeout_seconds=self.request_timeout_seconds,
        )
        try:
            response = await await_with_cancel(
                self.provider.complete(request, cancel=cancel),
                cancel=cancel,
                timeout_seconds=self.request_timeout_seconds,
            )
            self._validate_response(request, response)
            if response.finish_reason is FinishReason.LENGTH:
                raise ActionValidationError("review output was truncated")
            action = parse_review_action(response.content)
            # Validate every model path before connectivity can short-circuit.
            # These are output-contract failures, not repository failures.
            try:
                for path in action.recommended_repair_scope:
                    validate_relative_path(path)
                if repair_review:
                    for finding in action.findings:
                        for path in finding.affected_paths:
                            validate_relative_path(path)
            except PathSecurityError as exc:
                raise ActionValidationError('review paths violate path policy') from exc
            if repair_review and action.verdict.value != 'repair':
                raise ActionValidationError('repair guidance must request a repair verdict')
            if repair_review and action.verdict.value == 'repair' and not action.findings:
                raise ActionValidationError('repair review must provide an actionable finding')
            if repair_review and not action.recommended_repair_scope:
                raise ActionValidationError('repair review must provide a nonempty repair scope')
            if any(
                not path_is_within_scope(path, self.tool_session.write_scope)
                for path in action.recommended_repair_scope
            ):
                raise ActionValidationError("review repair scope exceeds task write scope")
            if repair_review and not any(
                path_is_within_scope(path, action.recommended_repair_scope)
                for finding in action.findings for path in finding.affected_paths
            ):
                raise ActionValidationError('repair review must connect an actionable finding to repair scope')
        except Exception as exc:
            self._audit = self._failed_audit(
                request,
                exc,
                response=locals().get("response"),
            )
            raise

        self._audit = ModelExchangeAudit(
            turn=1,
            request=request,
            request_hash=model_hash(request),
            response=response,
            response_hash=model_hash(response),
            action=action,
            outcome=AuditOutcome.ACCEPTED,
        )
        result = ReviewResult(
            review_id=self._new_uuid4(),
            source_revision=self.context.source_revision,
            verdict=action.verdict,
            findings=action.findings,
            confidence=action.confidence,
            recommended_repair_scope=action.recommended_repair_scope,
            reviewer_model=self.model,
            prompt_version=self.prompt_version,
        )
        return ReviewerOutcome(review=result, exchange=self._audit)

    async def _require_health(self, cancel: CancellationToken) -> None:
        try:
            health = await await_with_cancel(
                self.provider.health(),
                cancel=cancel,
                timeout_seconds=min(self.request_timeout_seconds, 30.0),
            )
        except (InferenceCancelledError, ProviderTimeoutError):
            raise
        except Exception as exc:
            raise ProviderHealthError("reviewer provider health check failed") from exc
        if (
            health.provider != self.provider_name
            or health.model != self.model
            or health.status is not ProviderHealthStatus.HEALTHY
        ):
            raise ProviderHealthError("reviewer provider is unhealthy or mismatched")

    def _new_uuid4(self) -> UUID:
        value = self.uuid_factory()
        if not isinstance(value, UUID) or value.version != 4:
            raise ValueError("reviewer UUID factory must return UUID4 values")
        return value

    @staticmethod
    def _validate_response(request: ModelRequest, response: ModelResponse) -> None:
        if response.call_id != request.call_id:
            raise ProviderProtocolError("review response belongs to another call")
        if response.provider != request.provider or response.model != request.model:
            raise ProviderProtocolError("review response identity differs from the request")

    @staticmethod
    def _failed_audit(
        request: ModelRequest,
        exc: Exception,
        *,
        response: ModelResponse | None,
    ) -> ModelExchangeAudit:
        if isinstance(exc, InferenceCancelledError):
            outcome = AuditOutcome.CANCELLED
        elif isinstance(exc, ProviderTimeoutError):
            outcome = AuditOutcome.TIMEOUT
        elif response is not None:
            outcome = AuditOutcome.REJECTED
        else:
            outcome = AuditOutcome.PROVIDER_ERROR
        return ModelExchangeAudit(
            turn=1,
            request=request,
            request_hash=model_hash(request),
            response=response,
            response_hash=model_hash(response) if response is not None else None,
            outcome=outcome,
            error_class=type(exc).__name__,
        )
