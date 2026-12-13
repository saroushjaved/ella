"""Deterministic Sandbox double for verifier tests; never executes code."""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timezone

from localforge.errors import SandboxProtocolError
from localforge.models import CancellationToken
from localforge.sandbox.protocol import (
    SandboxRequest,
    SandboxResult,
    await_sandbox_operation,
    validate_sandbox_result,
)


@dataclass(frozen=True, slots=True)
class ScriptedSandboxResult:
    result: SandboxResult
    delay_seconds: float = 0.0

    def __post_init__(self) -> None:
        if self.delay_seconds < 0:
            raise ValueError("scripted Sandbox delay must be nonnegative")


class ScriptedSandbox:
    def __init__(
        self,
        steps: Iterable[ScriptedSandboxResult | Exception],
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._steps = deque(steps)
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.requests: list[SandboxRequest] = []

    @property
    def remaining(self) -> int:
        return len(self._steps)

    async def run(
        self,
        request: SandboxRequest,
        *,
        cancel: CancellationToken,
    ) -> SandboxResult:
        cancel.raise_if_cancelled()
        self.requests.append(request)
        if not self._steps:
            raise SandboxProtocolError("scripted Sandbox sequence is exhausted")
        step = self._steps.popleft()
        if isinstance(step, Exception):
            raise step
        if step.delay_seconds:
            await await_sandbox_operation(
                asyncio.sleep(step.delay_seconds),
                cancel=cancel,
                timeout_seconds=request.limits.wall_time_seconds,
            )
        now = self.clock()
        if now.tzinfo is None:
            raise ValueError("scripted Sandbox clock must be timezone-aware UTC")
        validate_sandbox_result(request, step.result, observed_at=now)
        return step.result

    def assert_exhausted(self) -> None:
        if self._steps:
            raise AssertionError(f"{len(self._steps)} scripted Sandbox step(s) remain")
