"""Structured local planning adapter; plan application remains conductor-owned."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping
from uuid import UUID, uuid4

from pydantic import JsonValue

from localforge.agents.prompts import (
    PLANNER_PROMPT_VERSION,
    estimate_request_tokens,
    planner_messages,
)
from localforge.context.budget import canonical_json_bytes
from localforge.domain._base import SchemaModel, Sha256
from localforge.errors import (
    ActionValidationError,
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
    PlanAction,
    ProviderHealthStatus,
    await_with_cancel,
    model_hash,
    parse_plan_action,
    plan_action_schema,
)
from localforge.security import validate_path_set


class PlannerOutcome(SchemaModel):
    proposal: PlanAction
    proposal_hash: Sha256
    exchange: ModelExchangeAudit


class Planner:
    """Obtain and validate one local plan proposal without mutating state."""

    def __init__(
        self,
        *,
        provider: InferenceProvider,
        operation_id: UUID,
        source_hash: str,
        provider_name: str,
        model: str,
        allowed_check_ids: tuple[str, ...],
        max_input_tokens: int,
        max_output_tokens: int = 1024,
        temperature: float = 0.0,
        request_timeout_seconds: float = 300.0,
        prompt_version: str = PLANNER_PROMPT_VERSION,
        uuid_factory: Callable[[], UUID] = uuid4,
    ) -> None:
        if operation_id.version != 4:
            raise ValueError("planner operation_id must be UUID4")
        if len(source_hash) != 64 or any(char not in "0123456789abcdef" for char in source_hash):
            raise ValueError("planner source_hash must be lowercase SHA-256")
        if not allowed_check_ids or len(allowed_check_ids) != len(set(allowed_check_ids)):
            raise ValueError("planner allowed_check_ids must be nonempty and unique")
        if not 1 <= max_input_tokens <= 1_000_000:
            raise ValueError("planner input limit is outside policy")
        if not 1 <= max_output_tokens <= 100_000:
            raise ValueError("planner output limit is outside policy")
        if not 0 < request_timeout_seconds <= 3600:
            raise ValueError("planner timeout is outside policy")
        self.provider = provider
        self.operation_id = operation_id
        self.source_hash = source_hash
        self.provider_name = provider_name
        self.model = model
        self.allowed_check_ids = allowed_check_ids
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

    async def plan(
        self,
        *,
        objective: str,
        repository_summary: Mapping[str, JsonValue],
        cancel: CancellationToken,
    ) -> PlannerOutcome:
        if self._audit is not None:
            raise RuntimeError("a Planner instance can run only once")
        if not objective.strip() or len(objective) > 16_384:
            raise ValueError("planner objective must be 1..16384 nonblank characters")
        summary = dict(repository_summary)
        if len(canonical_json_bytes(summary)) > 262_144:
            raise WorkerLimitError("repository summary exceeds 256 KiB")
        await self._require_health(cancel)
        messages = planner_messages(
            objective=objective,
            repository_summary=summary,
            allowed_check_ids=self.allowed_check_ids,
        )
        schema = plan_action_schema()
        estimated = estimate_request_tokens(messages, schema)
        if estimated > self.max_input_tokens:
            raise WorkerLimitError("planner request exceeds the input limit")
        context_hash = hashlib.sha256(
            canonical_json_bytes({"objective": objective, "repository_summary": summary})
        ).hexdigest()
        request = ModelRequest(
            call_id=self._new_uuid4(),
            operation_id=self.operation_id,
            role=ModelRole.PLANNER,
            provider=self.provider_name,
            model=self.model,
            source_hash=self.source_hash,
            context_hash=context_hash,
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
                raise ActionValidationError("planner output was truncated")
            action = parse_plan_action(response.content)
            self._validate_proposal(action)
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
        return PlannerOutcome(
            proposal=action,
            proposal_hash=model_hash(action),
            exchange=self._audit,
        )

    def _validate_proposal(self, action: PlanAction) -> None:
        allowed = set(self.allowed_check_ids)
        for task in action.tasks:
            try:
                validate_path_set(task.write_scope, allow_ancestors=True)
            except Exception as exc:
                raise ActionValidationError(
                    f"plan task {task.key} has an unsafe write scope"
                ) from exc
            unknown = set(task.required_check_ids) - allowed
            if unknown:
                raise ActionValidationError(
                    f"plan task {task.key} requests untrusted check IDs"
                )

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
            raise ProviderHealthError("planner provider health check failed") from exc
        if (
            health.provider != self.provider_name
            or health.model != self.model
            or health.status is not ProviderHealthStatus.HEALTHY
        ):
            raise ProviderHealthError("planner provider is unhealthy or mismatched")

    def _new_uuid4(self) -> UUID:
        value = self.uuid_factory()
        if not isinstance(value, UUID) or value.version != 4:
            raise ValueError("planner UUID factory must return UUID4 values")
        return value

    @staticmethod
    def _validate_response(request: ModelRequest, response: ModelResponse) -> None:
        if response.call_id != request.call_id:
            raise ProviderProtocolError("planner response belongs to another call")
        if response.provider != request.provider or response.model != request.model:
            raise ProviderProtocolError("planner response identity differs from the request")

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
