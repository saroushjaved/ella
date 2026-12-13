"""Attempt contract and lifecycle."""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field, UUID4, model_validator

from localforge.domain._base import AbsolutePath, GitObjectId, GitRef, SchemaModel, Sha256, UtcDateTime
from localforge.errors import InvalidTransitionError


class AttemptKind(StrEnum):
    INITIAL = "initial"
    LOCAL_REPAIR = "local_repair"
    REVIEW_REPAIR = "review_repair"
    SUPERVISOR_REPAIR = "supervisor_repair"
    INTEGRATION_REPAIR = "integration_repair"


class AttemptStatus(StrEnum):
    PREPARING = "preparing"
    RUNNING = "running"
    VERIFYING = "verifying"
    PASSED = "passed"
    FAILED = "failed"
    INTERRUPTED = "interrupted"
    CANCELLED = "cancelled"


class FailureClass(StrEnum):
    IMPLEMENTATION = "implementation"
    VERIFICATION = "verification"
    TIMEOUT = "timeout"
    ENVIRONMENT = "environment"
    POLICY = "policy"
    PROTOCOL = "protocol"
    INTEGRATION = "integration"
    UNKNOWN = "unknown"


ATTEMPT_TRANSITIONS: dict[AttemptStatus, frozenset[AttemptStatus]] = {
    AttemptStatus.PREPARING: frozenset(
        {AttemptStatus.RUNNING, AttemptStatus.INTERRUPTED, AttemptStatus.CANCELLED}
    ),
    AttemptStatus.RUNNING: frozenset(
        {AttemptStatus.VERIFYING, AttemptStatus.INTERRUPTED, AttemptStatus.CANCELLED}
    ),
    AttemptStatus.VERIFYING: frozenset(
        {AttemptStatus.PASSED, AttemptStatus.FAILED, AttemptStatus.INTERRUPTED, AttemptStatus.CANCELLED}
    ),
    AttemptStatus.PASSED: frozenset(),
    AttemptStatus.FAILED: frozenset(),
    AttemptStatus.INTERRUPTED: frozenset(),
    AttemptStatus.CANCELLED: frozenset(),
}


def validate_attempt_transition(current: AttemptStatus, target: AttemptStatus) -> None:
    if target not in ATTEMPT_TRANSITIONS[current]:
        raise InvalidTransitionError(f"attempt transition {current.value} -> {target.value} is invalid")


class Attempt(SchemaModel):
    id: UUID4
    task_id: UUID4
    ordinal: int = Field(ge=1, le=1_000_000)
    kind: AttemptKind
    previous_attempt_id: UUID4 | None = None
    base_sha: GitObjectId
    input_manifest_hash: Sha256
    workspace_path: AbsolutePath
    session_id: UUID4
    status: AttemptStatus
    failure_class: FailureClass | None = None
    failure_fingerprint: Sha256 | None = None
    checkpoint_ref: GitRef | None = None
    candidate_ref: GitRef | None = None
    version: int = Field(default=0, ge=0)
    created_at: UtcDateTime
    started_at: UtcDateTime | None = None
    finished_at: UtcDateTime | None = None

    @model_validator(mode="after")
    def state_is_consistent(self) -> "Attempt":
        terminal = {
            AttemptStatus.PASSED,
            AttemptStatus.FAILED,
            AttemptStatus.INTERRUPTED,
            AttemptStatus.CANCELLED,
        }
        if self.previous_attempt_id == self.id:
            raise ValueError("previous_attempt_id must refer to another attempt")
        if self.status is not AttemptStatus.PREPARING and self.started_at is None:
            raise ValueError("started_at is required after preparation")
        if self.status in terminal and self.finished_at is None:
            raise ValueError("terminal attempt requires finished_at")
        if self.status not in terminal and self.finished_at is not None:
            raise ValueError("non-terminal attempt cannot have finished_at")
        if self.status is AttemptStatus.FAILED and (
            self.failure_class is None or self.failure_fingerprint is None
        ):
            raise ValueError("failed attempt requires failure class and fingerprint")
        if self.failure_fingerprint is not None and self.failure_class is None:
            raise ValueError("failure fingerprint requires failure class")
        if self.started_at is not None and self.started_at < self.created_at:
            raise ValueError("started_at must not precede created_at")
        if self.finished_at is not None and self.started_at is not None and self.finished_at < self.started_at:
            raise ValueError("finished_at must not precede started_at")
        return self
