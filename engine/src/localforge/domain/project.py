"""Project contract and lifecycle."""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field, JsonValue, UUID4, field_validator, model_validator

from localforge.domain._base import (
    AbsolutePath,
    GitObjectId,
    GitRef,
    LongText,
    MAX_STRUCTURED_BYTES,
    SchemaModel,
    Sha256,
    UtcDateTime,
    structured_size,
)
from localforge.errors import InvalidTransitionError


class ProjectProfile(StrEnum):
    PYTHON_CLI = "python_cli"
    FASTAPI = "fastapi"


class ProjectStatus(StrEnum):
    DRAFT = "draft"
    READY = "ready"
    RUNNING = "running"
    VERIFYING = "verifying"
    PAUSING = "pausing"
    PAUSED = "paused"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


PROJECT_TRANSITIONS: dict[ProjectStatus, frozenset[ProjectStatus]] = {
    ProjectStatus.DRAFT: frozenset({ProjectStatus.READY}),
    ProjectStatus.READY: frozenset({ProjectStatus.RUNNING, ProjectStatus.CANCELLED}),
    ProjectStatus.RUNNING: frozenset(
        {ProjectStatus.VERIFYING, ProjectStatus.PAUSING, ProjectStatus.CANCELLED, ProjectStatus.FAILED}
    ),
    ProjectStatus.VERIFYING: frozenset(
        {ProjectStatus.SUCCEEDED, ProjectStatus.PAUSING, ProjectStatus.FAILED}
    ),
    ProjectStatus.PAUSING: frozenset({ProjectStatus.PAUSED, ProjectStatus.FAILED}),
    ProjectStatus.PAUSED: frozenset({ProjectStatus.RUNNING, ProjectStatus.CANCELLED}),
    ProjectStatus.SUCCEEDED: frozenset(),
    ProjectStatus.FAILED: frozenset(),
    ProjectStatus.CANCELLED: frozenset(),
}


def validate_project_transition(current: ProjectStatus, target: ProjectStatus) -> None:
    if target not in PROJECT_TRANSITIONS[current]:
        raise InvalidTransitionError(f"project transition {current.value} -> {target.value} is invalid")


class SupervisorPolicySnapshot(SchemaModel):
    enabled: bool
    automatic: bool
    max_guided_repairs_per_task: int = Field(default=0, ge=0, le=1)
    max_calls_per_project: int = Field(ge=0, le=100)
    max_input_tokens_per_call: int = Field(ge=1, le=1_000_000)
    max_output_tokens_per_call: int = Field(ge=1, le=100_000)
    max_project_cost_usd: float = Field(ge=0, le=100_000, allow_inf_nan=False)


class Project(SchemaModel):
    id: UUID4
    objective: LongText
    repository_path: AbsolutePath
    profile: ProjectProfile
    initial_sha: GitObjectId
    integration_ref: GitRef
    integration_tip: GitObjectId
    plan_version: int = Field(ge=1)
    architecture_hash: Sha256
    policy_snapshot: dict[str, JsonValue]
    supervisor_policy: SupervisorPolicySnapshot
    status: ProjectStatus
    version: int = Field(ge=0)
    created_at: UtcDateTime
    updated_at: UtcDateTime

    @field_validator("policy_snapshot")
    @classmethod
    def policy_is_bounded(cls, value: dict[str, JsonValue]) -> dict[str, JsonValue]:
        if structured_size(value) > MAX_STRUCTURED_BYTES:
            raise ValueError("policy_snapshot exceeds 64 KiB")
        return value

    @model_validator(mode="after")
    def timestamps_are_ordered(self) -> "Project":
        if self.updated_at < self.created_at:
            raise ValueError("updated_at must not precede created_at")
        return self
