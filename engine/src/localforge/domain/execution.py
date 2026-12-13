"""Context, artifact, model-run, review and verification contracts."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import Field, UUID4, field_validator, model_validator

from localforge.domain._base import (
    GitObjectId,
    LongText,
    RelativePath,
    SchemaModel,
    Sha256,
    ShortText,
    UtcDateTime,
)
from localforge.domain.task import TaskContract


class ArtifactKind(StrEnum):
    CONTEXT = "context"
    MODEL_INPUT = "model_input"
    MODEL_OUTPUT = "model_output"
    COMMAND_STDOUT = "command_stdout"
    COMMAND_STDERR = "command_stderr"
    VERIFICATION = "verification"
    REPORT = "report"
    OTHER = "other"


class RetentionClass(StrEnum):
    EPHEMERAL = "ephemeral"
    PROJECT = "project"
    AUDIT = "audit"


class ArtifactRef(SchemaModel):
    sha256: Sha256
    kind: ArtifactKind
    relative_path: RelativePath
    byte_length: int = Field(ge=0, le=1_073_741_824)
    retention_class: RetentionClass
    redacted: bool = False
    truncated: bool = False


class SourceRange(SchemaModel):
    start_line: int = Field(ge=1, le=10_000_000)
    end_line: int = Field(ge=1, le=10_000_000)

    @model_validator(mode="after")
    def ordered(self) -> "SourceRange":
        if self.end_line < self.start_line:
            raise ValueError("end_line must not precede start_line")
        return self


class InstructionItem(SchemaModel):
    kind: Literal["instruction"] = "instruction"
    source: ShortText
    content: LongText
    sha256: Sha256
    priority: int = Field(ge=0, le=1_000_000)
    token_estimate: int = Field(ge=0, le=1_000_000)


class FileItem(SchemaModel):
    kind: Literal["file"] = "file"
    path: RelativePath
    ranges: tuple[SourceRange, ...] = Field(default=(), max_length=256)
    sha256: Sha256
    content: str = Field(max_length=262_144)
    reason: LongText
    priority: int = Field(ge=0, le=1_000_000)
    token_estimate: int = Field(ge=0, le=1_000_000)


class DiffItem(SchemaModel):
    kind: Literal["diff"] = "diff"
    path: RelativePath
    base_sha256: Sha256 | None = None
    result_sha256: Sha256 | None = None
    content: str = Field(min_length=1, max_length=262_144)
    priority: int = Field(ge=0, le=1_000_000)
    token_estimate: int = Field(ge=0, le=1_000_000)


class TestItem(SchemaModel):
    kind: Literal["test"] = "test"
    command_id: ShortText
    status: ShortText
    summary: LongText
    artifact: ArtifactRef | None = None
    priority: int = Field(ge=0, le=1_000_000)
    token_estimate: int = Field(ge=0, le=1_000_000)


class PreviousAttemptItem(SchemaModel):
    kind: Literal["previous_attempt"] = "previous_attempt"
    attempt_id: UUID4
    summary: LongText
    failure_fingerprint: Sha256 | None = None
    priority: int = Field(ge=0, le=1_000_000)
    token_estimate: int = Field(ge=0, le=1_000_000)


class ContextBundle(SchemaModel):
    bundle_id: UUID4
    source_revision: GitObjectId
    selection_policy_version: ShortText
    task_contract: TaskContract
    instruction_items: tuple[InstructionItem, ...] = Field(default=(), max_length=256)
    file_items: tuple[FileItem, ...] = Field(default=(), max_length=256)
    diff_items: tuple[DiffItem, ...] = Field(default=(), max_length=256)
    test_items: tuple[TestItem, ...] = Field(default=(), max_length=256)
    previous_attempt_items: tuple[PreviousAttemptItem, ...] = Field(default=(), max_length=64)
    token_budget: int = Field(ge=1, le=1_000_000)
    estimated_tokens: int = Field(ge=0, le=1_000_000)
    truncated: bool
    omitted_item_hashes: tuple[Sha256, ...] = Field(default=(), max_length=4096)
    bundle_hash: Sha256

    @field_validator("omitted_item_hashes")
    @classmethod
    def omitted_hashes_are_unique(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if len(value) != len(set(value)):
            raise ValueError("omitted_item_hashes must be unique")
        return value

    @model_validator(mode="after")
    def budget_is_consistent(self) -> "ContextBundle":
        if self.estimated_tokens > self.token_budget:
            raise ValueError("estimated_tokens exceeds token_budget")
        if not self.truncated and self.omitted_item_hashes:
            raise ValueError("omitted items require truncated=true")
        return self


class VerificationStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    FLAKY = "flaky"
    TIMEOUT = "timeout"
    INTERRUPTED = "interrupted"
    ENVIRONMENT_ERROR = "environment_error"


class CommandResult(SchemaModel):
    command_id: ShortText
    status: VerificationStatus
    required: bool
    exit_code: int | None = Field(default=None, ge=-2_147_483_648, le=2_147_483_647)
    duration_ms: int = Field(ge=0, le=604_800_000)
    stdout: ArtifactRef | None = None
    stderr: ArtifactRef | None = None

    @model_validator(mode="after")
    def exit_status_is_consistent(self) -> "CommandResult":
        if self.status in {VerificationStatus.TIMEOUT, VerificationStatus.INTERRUPTED}:
            return self
        if self.exit_code is None:
            raise ValueError("completed command requires exit_code")
        if self.status is VerificationStatus.PASS and self.exit_code != 0:
            raise ValueError("passing command requires exit_code 0")
        return self


class VerificationResult(SchemaModel):
    run_id: UUID4
    attempt_id: UUID4
    source_tree_sha: GitObjectId
    policy_hash: Sha256
    environment_image_hash: Sha256
    commands: tuple[CommandResult, ...] = Field(min_length=1, max_length=256)
    status: VerificationStatus
    output_artifacts: tuple[ArtifactRef, ...] = Field(default=(), max_length=1024)
    started_at: UtcDateTime
    finished_at: UtcDateTime

    @model_validator(mode="after")
    def result_is_consistent(self) -> "VerificationResult":
        if self.finished_at < self.started_at:
            raise ValueError("finished_at must not precede started_at")
        ids = tuple(command.command_id for command in self.commands)
        if len(ids) != len(set(ids)):
            raise ValueError("command IDs must be unique")
        if self.status is VerificationStatus.PASS and any(
            command.required and command.status is not VerificationStatus.PASS
            for command in self.commands
        ):
            raise ValueError("overall pass requires every required command to pass")
        return self


class ReviewVerdict(StrEnum):
    PASS = "pass"
    REPAIR = "repair"
    ESCALATE = "escalate"


class FindingSeverity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ReviewFinding(SchemaModel):
    severity: FindingSeverity
    description: LongText
    affected_paths: tuple[RelativePath, ...] = Field(default=(), max_length=32)


class ReviewResult(SchemaModel):
    review_id: UUID4
    source_revision: GitObjectId
    verdict: ReviewVerdict
    findings: tuple[ReviewFinding, ...] = Field(default=(), max_length=128)
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)
    recommended_repair_scope: tuple[RelativePath, ...] = Field(default=(), max_length=64)
    reviewer_model: ShortText
    prompt_version: ShortText

    @model_validator(mode="after")
    def verdict_is_consistent(self) -> "ReviewResult":
        if self.verdict is ReviewVerdict.PASS and self.findings:
            raise ValueError("passing review cannot contain findings")
        return self


class AgentRole(StrEnum):
    WORKER = "worker"
    REVIEWER = "reviewer"
    SUPERVISOR = "supervisor"


class AgentRunStatus(StrEnum):
    STARTED = "started"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    INTERRUPTED = "interrupted"


class AgentRun(SchemaModel):
    id: UUID4
    attempt_id: UUID4
    role: AgentRole
    source_revision: GitObjectId
    prompt_version: ShortText
    context_artifact_hash: Sha256
    model_call_id: UUID4
    structured_output_artifact: ArtifactRef | None = None
    status: AgentRunStatus
    created_at: UtcDateTime
    finished_at: UtcDateTime | None = None

    @model_validator(mode="after")
    def completion_is_consistent(self) -> "AgentRun":
        terminal = {AgentRunStatus.SUCCEEDED, AgentRunStatus.FAILED, AgentRunStatus.INTERRUPTED}
        if (self.status in terminal) != (self.finished_at is not None):
            raise ValueError("terminal agent run requires finished_at and active run forbids it")
        if self.finished_at is not None and self.finished_at < self.created_at:
            raise ValueError("finished_at must not precede created_at")
        return self
