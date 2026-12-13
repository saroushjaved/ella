"""Canonical, versioned LocalForge configuration."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, HttpUrl, ValidationError, field_validator, model_validator

from localforge.domain._base import SchemaModel, ShortText
from localforge.errors import ConfigurationError

MAX_CONFIG_BYTES = 1024 * 1024


class OpenAICompatibleEndpoint(SchemaModel):
    provider: Literal["openai_compatible"] = "openai_compatible"
    base_url: HttpUrl = HttpUrl("http://127.0.0.1:8080/v1")
    model: ShortText = "Qwen2.5-Coder-7B-Instruct-Q4_K_M"
    request_timeout_seconds: int = Field(default=300, ge=1, le=3600)


class ResponsesEndpoint(SchemaModel):
    provider: Literal["responses"] = "responses"
    model: ShortText = "gpt-6-astra"
    request_timeout_seconds: int = Field(default=600, ge=1, le=3600)


ModelEndpoint = Annotated[
    OpenAICompatibleEndpoint | ResponsesEndpoint,
    Field(discriminator="provider"),
]


class RuntimeSettings(SchemaModel):
    logical_workers: int = Field(default=2, ge=1, le=64)
    inference_slots: int = Field(default=1, ge=1, le=64)
    sandbox_slots: int = Field(default=1, ge=1, le=64)
    integration_slots: Literal[1] = 1

    @model_validator(mode="after")
    def slots_fit_workers(self) -> RuntimeSettings:
        if self.inference_slots > self.logical_workers:
            raise ValueError("inference_slots cannot exceed logical_workers")
        return self


class ContextSettings(SchemaModel):
    request_context_tokens: int = Field(default=4096, ge=1024, le=1_000_000)
    worker_input_tokens: int = Field(default=2816, ge=1)
    max_output_tokens: int = Field(default=1024, ge=1)
    safety_margin_tokens: int = Field(default=256, ge=0)

    @model_validator(mode="after")
    def budget_fits_context(self) -> ContextSettings:
        total = self.worker_input_tokens + self.max_output_tokens + self.safety_margin_tokens
        if total > self.request_context_tokens:
            raise ValueError("worker input, output and safety margin exceed request context")
        return self


class SandboxSettings(SchemaModel):
    required: bool = True
    network_enabled: Literal[False] = False
    backend: Literal['windows_sandbox', 'linux_docker'] = 'windows_sandbox'


class SupervisorSettings(SchemaModel):
    automatic: bool = True
    require_project_opt_in: bool = True
    provider: Literal["codex_subscription", "responses"] = "codex_subscription"
    model: ShortText = "gpt-6-astra"
    codex_command: ShortText = "codex"
    request_timeout_seconds: int = Field(default=600, ge=1, le=3600)
    max_calls_per_project: int = Field(default=6, ge=0, le=100)
    max_guided_repairs_per_task: int = Field(default=0, ge=0, le=1)
    max_input_tokens_per_call: int = Field(default=20_000, ge=1, le=1_000_000)
    max_output_tokens_per_call: int = Field(default=3_000, ge=1, le=100_000)
    max_project_cost_usd: float = Field(default=3.0, ge=0, le=100_000, allow_inf_nan=False)
    max_global_cost_usd_per_day: float = Field(default=10.0, ge=0, le=1_000_000, allow_inf_nan=False)
    max_local_repairs_before_escalation: int = Field(default=2, ge=0, le=100)
    price_snapshot_date: str = Field(default="2026-09-24", pattern=r"^\d{4}-\d{2}-\d{2}$")
    input_microusd_per_million: int = Field(default=10_000_000, ge=0)
    cached_input_microusd_per_million: int = Field(default=1_000_000, ge=0)
    cache_write_microusd_per_million: int = Field(default=12_500_000, ge=0)
    output_microusd_per_million: int = Field(default=50_000_000, ge=0)


class ProjectBudgetOverride(SchemaModel):
    """Optional project caps; callers cannot raise the conductor's ceilings."""

    max_calls_per_project: int | None = Field(default=None, ge=0, le=100)
    max_input_tokens_per_call: int | None = Field(default=None, ge=1, le=1_000_000)
    max_output_tokens_per_call: int | None = Field(default=None, ge=1, le=100_000)
    max_project_cost_usd: float | None = Field(default=None, ge=0, le=100_000, allow_inf_nan=False)


class Settings(SchemaModel):
    state_root: str = Field(default=".localforge", min_length=1, max_length=4096)
    runtime: RuntimeSettings = Field(default_factory=RuntimeSettings)
    context: ContextSettings = Field(default_factory=ContextSettings)
    worker: ModelEndpoint = Field(default_factory=OpenAICompatibleEndpoint)
    reviewer: ModelEndpoint = Field(default_factory=OpenAICompatibleEndpoint)
    sandbox: SandboxSettings = Field(default_factory=SandboxSettings)
    supervisor: SupervisorSettings = Field(default_factory=SupervisorSettings)

    @field_validator("state_root")
    @classmethod
    def state_root_is_safe_text(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("state_root must not contain NUL")
        return value

    @classmethod
    def from_toml(cls, path: Path) -> Settings:
        """Load one bounded TOML file without reading secrets from environment."""

        try:
            size = path.stat().st_size
            if size > MAX_CONFIG_BYTES:
                raise ConfigurationError("configuration file exceeds 1 MiB")
            with path.open("rb") as stream:
                data = tomllib.load(stream)
            return cls.model_validate(data)
        except ConfigurationError:
            raise
        except (OSError, tomllib.TOMLDecodeError, ValidationError) as exc:
            raise ConfigurationError(f"invalid configuration {path}: {exc}") from exc
