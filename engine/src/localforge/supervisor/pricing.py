"""Integer token pricing and auditable provider price snapshots."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from pydantic import Field, HttpUrl, model_validator

from localforge.domain._base import SchemaModel, ShortText
from localforge.supervisor.protocol import SupervisorUsage

if TYPE_CHECKING:
    from localforge.config import SupervisorSettings

TOKENS_PER_MILLION = 1_000_000


def _ceil_div(numerator: int, denominator: int) -> int:
    return (numerator + denominator - 1) // denominator


class PriceSnapshot(SchemaModel):
    provider: ShortText = "openai"
    model: ShortText
    effective_date: date
    source_url: HttpUrl
    service_tier: ShortText = "standard"
    input_microusd_per_million: int = Field(ge=0)
    cached_input_microusd_per_million: int = Field(ge=0)
    cache_write_microusd_per_million: int = Field(ge=0)
    output_microusd_per_million: int = Field(ge=0)

    @model_validator(mode="after")
    def cached_input_is_not_more_expensive(self) -> PriceSnapshot:
        if self.cached_input_microusd_per_million > self.input_microusd_per_million:
            raise ValueError("cached input rate exceeds ordinary input rate")
        return self

    def worst_case_cost(self, input_tokens: int, output_tokens: int) -> int:
        input_rate = max(
            self.input_microusd_per_million,
            self.cached_input_microusd_per_million,
            self.cache_write_microusd_per_million,
        )
        return _ceil_div(
            input_tokens * input_rate + output_tokens * self.output_microusd_per_million,
            TOKENS_PER_MILLION,
        )

    def actual_cost(self, usage: SupervisorUsage) -> int:
        weighted = (
            usage.ordinary_input_tokens * self.input_microusd_per_million
            + usage.cached_input_tokens * self.cached_input_microusd_per_million
            + usage.cache_write_tokens * self.cache_write_microusd_per_million
            + usage.output_tokens * self.output_microusd_per_million
        )
        return _ceil_div(weighted, TOKENS_PER_MILLION)


def standard_astra_price_snapshot() -> PriceSnapshot:
    """Official Standard pricing observed on 2026-09-24."""

    return PriceSnapshot(
        model="gpt-6-astra",
        effective_date=date(2026, 9, 24),
        source_url="https://developers.openai.com/api/docs/pricing",
        input_microusd_per_million=10_000_000,
        cached_input_microusd_per_million=1_000_000,
        cache_write_microusd_per_million=12_500_000,
        output_microusd_per_million=50_000_000,
    )


def chatgpt_subscription_snapshot(model: str = "gpt-6-astra") -> PriceSnapshot:
    """Track subscription usage without pretending it is metered API spend."""

    return PriceSnapshot(
        provider="chatgpt",
        model=model,
        effective_date=date(2026, 9, 24),
        source_url="https://learn.chatgpt.com/docs/auth",
        service_tier="plus",
        input_microusd_per_million=0,
        cached_input_microusd_per_million=0,
        cache_write_microusd_per_million=0,
        output_microusd_per_million=0,
    )


def price_snapshot_from_settings(settings: SupervisorSettings) -> PriceSnapshot:
    """Freeze runtime pricing configuration into an auditable call snapshot."""

    if settings.provider == "codex_subscription":
        return chatgpt_subscription_snapshot(settings.model)

    return PriceSnapshot(
        model=settings.model,
        effective_date=date.fromisoformat(settings.price_snapshot_date),
        source_url="https://developers.openai.com/api/docs/pricing",
        input_microusd_per_million=settings.input_microusd_per_million,
        cached_input_microusd_per_million=settings.cached_input_microusd_per_million,
        cache_write_microusd_per_million=settings.cache_write_microusd_per_million,
        output_microusd_per_million=settings.output_microusd_per_million,
    )
