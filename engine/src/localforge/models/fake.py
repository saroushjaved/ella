"""Deterministic inference provider for worker, reviewer, and planner tests."""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timezone

from localforge.domain.events import BillingState, ModelUsage
from localforge.errors import ProviderProtocolError
from localforge.models.protocol import (
    CancellationToken,
    FinishReason,
    ModelRequest,
    ModelResponse,
    ProviderHealth,
    ProviderHealthStatus,
    await_with_cancel,
)


@dataclass(frozen=True, slots=True)
class ScriptedResponse:
    content: str
    finish_reason: FinishReason = FinishReason.STOP
    response_id: str | None = None
    input_tokens: int | None = None
    output_tokens: int = 1
    cached_tokens: int = 0
    cache_write_tokens: int = 0
    reasoning_tokens: int | None = None
    delay_seconds: float = 0.0

    def __post_init__(self) -> None:
        if not self.content:
            raise ValueError("scripted response content must not be empty")
        if self.delay_seconds < 0:
            raise ValueError("scripted response delay must be nonnegative")
        for value in (
            self.input_tokens,
            self.output_tokens,
            self.cached_tokens,
            self.cache_write_tokens,
            self.reasoning_tokens,
        ):
            if value is not None and value < 0:
                raise ValueError("scripted token counts must be nonnegative")


ScriptedStep = ScriptedResponse | Exception


class ScriptedInferenceProvider:
    """Return a fixed sequence and record every provider-neutral request."""

    def __init__(
        self,
        steps: Iterable[ScriptedStep],
        *,
        provider: str = "scripted",
        model: str = "scripted-local-model",
        health_status: ProviderHealthStatus = ProviderHealthStatus.HEALTHY,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.provider = provider
        self.model = model
        self._steps = deque(steps)
        self.health_status = health_status
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.requests: list[ModelRequest] = []

    @property
    def remaining(self) -> int:
        return len(self._steps)

    async def complete(
        self,
        request: ModelRequest,
        *,
        cancel: CancellationToken,
    ) -> ModelResponse:
        cancel.raise_if_cancelled()
        if request.provider != self.provider:
            raise ProviderProtocolError("scripted request names another provider")
        if request.model != self.model:
            raise ProviderProtocolError("scripted request names another model")
        self.requests.append(request)
        if not self._steps:
            raise ProviderProtocolError("scripted provider sequence is exhausted")
        step = self._steps.popleft()
        if isinstance(step, Exception):
            raise step
        if step.delay_seconds:
            await await_with_cancel(
                asyncio.sleep(step.delay_seconds),
                cancel=cancel,
                timeout_seconds=request.timeout_seconds,
            )
        cancel.raise_if_cancelled()
        index = len(self.requests)
        response_id = step.response_id or f"scripted-{index}"
        input_tokens = (
            request.estimated_input_tokens
            if step.input_tokens is None
            else step.input_tokens
        )
        if step.cached_tokens + step.cache_write_tokens > input_tokens:
            raise ProviderProtocolError(
                "scripted cached and cache-write tokens exceed input tokens"
            )
        usage = ModelUsage(
            call_id=request.call_id,
            provider=self.provider,
            model=self.model,
            request_id=response_id,
            input_tokens=input_tokens,
            cached_tokens=step.cached_tokens,
            cache_write_tokens=step.cache_write_tokens,
            output_tokens=step.output_tokens,
            reasoning_tokens=step.reasoning_tokens,
            latency_ms=round(step.delay_seconds * 1000),
            estimated_cost_usd=0.0,
            billing_state=BillingState.SETTLED,
        )
        return ModelResponse(
            call_id=request.call_id,
            response_id=response_id,
            provider=self.provider,
            model=self.model,
            content=step.content,
            finish_reason=step.finish_reason,
            usage=usage,
        )

    async def health(self) -> ProviderHealth:
        checked = self.clock()
        if checked.tzinfo is None:
            raise ValueError("scripted provider clock must return an aware UTC timestamp")
        return ProviderHealth(
            provider=self.provider,
            model=self.model,
            status=self.health_status,
            detail=(
                "Scripted provider is ready."
                if self.health_status is ProviderHealthStatus.HEALTHY
                else "Scripted provider is configured unhealthy."
            ),
            checked_at=checked.astimezone(timezone.utc),
        )

    def assert_exhausted(self) -> None:
        if self._steps:
            raise AssertionError(f"{len(self._steps)} scripted responses were not consumed")
