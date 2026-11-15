"""Auditable event and model-usage contracts."""

from __future__ import annotations

from enum import StrEnum
from pydantic import Field, JsonValue, UUID4, field_validator

from localforge.domain._base import MAX_STRUCTURED_BYTES, SchemaModel, ShortText, UtcDateTime, structured_size


class BillingState(StrEnum):
    RESERVED = "reserved"
    SETTLED = "settled"
    RELEASED = "released"
    UNKNOWN = "unknown"


class ModelUsage(SchemaModel):
    call_id: UUID4
    provider: ShortText
    model: ShortText
    request_id: ShortText
    input_tokens: int = Field(ge=0)
    cached_tokens: int = Field(ge=0)
    cache_write_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    reasoning_tokens: int | None = Field(default=None, ge=0)
    latency_ms: int = Field(ge=0, le=604_800_000)
    estimated_cost_usd: float = Field(ge=0, allow_inf_nan=False)
    billing_state: BillingState


class Event(SchemaModel):
    sequence: int = Field(ge=1)
    event_id: UUID4
    project_id: UUID4
    task_id: UUID4 | None = None
    attempt_id: UUID4 | None = None
    entity_type: ShortText
    entity_id: UUID4
    event_type: ShortText
    entity_version: int = Field(ge=0)
    occurred_at: UtcDateTime
    monotonic_duration_ms: int | None = Field(default=None, ge=0, le=604_800_000)
    payload: dict[str, JsonValue]
    redacted: bool

    @field_validator("payload")
    @classmethod
    def payload_is_bounded(cls, value: dict[str, JsonValue]) -> dict[str, JsonValue]:
        if structured_size(value) > MAX_STRUCTURED_BYTES:
            raise ValueError("event payload exceeds 64 KiB")
        return value
