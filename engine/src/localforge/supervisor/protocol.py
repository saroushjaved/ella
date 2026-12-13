"""Provider-neutral supervisor request and response contracts."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from pydantic import Field

from localforge.domain._base import SchemaModel, ShortText
from localforge.domain.project import Project
from localforge.domain.supervisor import EscalationPacket, SupervisorDecision


class SupervisorUsage(SchemaModel):
    input_tokens: int = Field(ge=0)
    cached_input_tokens: int = Field(default=0, ge=0)
    cache_write_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(ge=0)
    reasoning_output_tokens: int = Field(default=0, ge=0)

    @property
    def ordinary_input_tokens(self) -> int:
        value = self.input_tokens - self.cached_input_tokens - self.cache_write_tokens
        if value < 0:
            raise ValueError("cached and cache-write tokens exceed input tokens")
        return value


class SupervisorResult(SchemaModel):
    response_id: ShortText
    decision: SupervisorDecision
    usage: SupervisorUsage


class SupervisorReceipt(SchemaModel):
    """Measured provider outcome, independent of whether its advice is usable."""

    response_id: ShortText
    usage: SupervisorUsage


class SupervisorProvider(Protocol):
    def decide(
        self, project: Project, packet: EscalationPacket, *, request_key: str,
        automatic: bool = True, attempt_id: UUID | None = None,
    ) -> SupervisorResult:
        """Return one structured decision or raise a typed supervisor error."""
