"""Bounded cloud-escalation contracts; no provider client lives here."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field, UUID4, field_validator, model_validator

from localforge.domain.attempt import FailureClass
from localforge.domain._base import GitObjectId, LongText, RelativePath, SchemaModel, Sha256, ShortText
from localforge.domain.execution import ContextBundle, ReviewResult, SourceRange
from localforge.domain.task import AcceptanceCriterion, TaskContract

MAX_ESCALATION_DIFF_BYTES = 60 * 1024
MAX_ESCALATION_FILE_BYTES = 16 * 1024
MAX_ESCALATION_FAILURE_BYTES = 24 * 1024


class EscalationTrigger(StrEnum):
    ARCHITECTURE_CONTRADICTION = "architecture_contradiction"
    REPEATED_DISTINCT_FAILURES = "repeated_distinct_failures"
    SECURITY_FLAW = "security_flaw"
    INTEGRATED_ASSUMPTION_INVALIDATED = "integrated_assumption_invalidated"
    FINAL_REVIEW = "final_review"


class EscalationFile(SchemaModel):
    path: RelativePath
    ranges: tuple[SourceRange, ...] = Field(default=(), max_length=128)
    sha256: Sha256
    content: str
    redacted: bool = False
    truncated: bool = False

    @field_validator("content")
    @classmethod
    def content_is_bounded(cls, value: str) -> str:
        if len(value.encode("utf-8")) > MAX_ESCALATION_FILE_BYTES:
            raise ValueError("escalation file content exceeds 16 KiB")
        return value


class FailureSummary(SchemaModel):
    failure_class: FailureClass
    fingerprint: Sha256
    summary: LongText
    bounded_output: str = Field(max_length=24_576)


class AttemptSummary(SchemaModel):
    attempt_id: UUID4
    ordinal: int = Field(ge=1, le=1_000_000)
    candidate_sha: GitObjectId | None = None
    failure_fingerprint: Sha256 | None = None
    summary: LongText


class RedactionMetadata(SchemaModel):
    applied: bool
    rule_version: ShortText
    redacted_item_count: int = Field(ge=0, le=1_000_000)
    truncated: bool
    omitted_hashes: tuple[Sha256, ...] = Field(default=(), max_length=4096)


class EscalationPacket(SchemaModel):
    packet_version: Literal[1] = 1
    packet_id: UUID4
    project_id: UUID4
    task_id: UUID4
    trigger: EscalationTrigger
    project_objective: LongText
    architecture_version: int = Field(ge=1)
    architecture_hash: Sha256
    task_contract: TaskContract
    acceptance_criteria: tuple[AcceptanceCriterion, ...] = Field(min_length=1, max_length=128)
    dependency_integrated_shas: tuple[GitObjectId, ...] = Field(default=(), max_length=256)
    source_tree_sha: GitObjectId
    candidate_sha: GitObjectId | None = None
    affected_files: tuple[EscalationFile, ...] = Field(default=(), max_length=32)
    bounded_context: ContextBundle
    diff: str
    failures: tuple[FailureSummary, ...] = Field(default=(), max_length=64)
    attempts: tuple[AttemptSummary, ...] = Field(default=(), max_length=64)
    reviewer_diagnosis: ReviewResult | None = None
    question: LongText
    redaction: RedactionMetadata
    packet_hash: Sha256

    @field_validator("diff")
    @classmethod
    def diff_is_bounded(cls, value: str) -> str:
        if len(value.encode("utf-8")) > MAX_ESCALATION_DIFF_BYTES:
            raise ValueError("escalation diff exceeds 60 KiB")
        return value

    @model_validator(mode="after")
    def packet_is_bounded(self) -> "EscalationPacket":
        total = sum(len(item.bounded_output.encode("utf-8")) for item in self.failures)
        if total > MAX_ESCALATION_FAILURE_BYTES:
            raise ValueError("combined escalation failure output exceeds 24 KiB")
        if len(self.dependency_integrated_shas) != len(set(self.dependency_integrated_shas)):
            raise ValueError("dependency_integrated_shas must be unique")
        if self.bounded_context.estimated_tokens > 20_000:
            raise ValueError("escalation context exceeds 20,000 visible input tokens")
        return self


class UpdateTaskOperation(SchemaModel):
    kind: Literal["update_task"] = "update_task"
    task_id: UUID4
    description: LongText | None = None
    acceptance_criteria: tuple[AcceptanceCriterion, ...] | None = Field(default=None, max_length=128)

    @model_validator(mode="after")
    def has_change(self) -> "UpdateTaskOperation":
        if self.description is None and self.acceptance_criteria is None:
            raise ValueError("update_task operation must contain an allowed change")
        return self


class AddDependencyOperation(SchemaModel):
    kind: Literal["add_dependency"] = "add_dependency"
    task_id: UUID4
    prerequisite_task_id: UUID4

    @model_validator(mode="after")
    def no_self_dependency(self) -> "AddDependencyOperation":
        if self.task_id == self.prerequisite_task_id:
            raise ValueError("a task cannot depend on itself")
        return self


class RemoveDependencyOperation(SchemaModel):
    kind: Literal["remove_dependency"] = "remove_dependency"
    task_id: UUID4
    prerequisite_task_id: UUID4

    @model_validator(mode="after")
    def no_self_dependency(self) -> "RemoveDependencyOperation":
        if self.task_id == self.prerequisite_task_id:
            raise ValueError("a task cannot depend on itself")
        return self


ReplanOperation = Annotated[
    UpdateTaskOperation | AddDependencyOperation | RemoveDependencyOperation,
    Field(discriminator="kind"),
]


class SupervisorDecisionKind(StrEnum):
    NO_CHANGE = "no_change"
    LOCAL_REPAIR = "local_repair"
    REPLAN = "replan"
    BLOCK = "block"
    REQUIRE_HUMAN = "require_human"
    APPROVE = "approve"


class SafetyFlag(StrEnum):
    NONE = "none"
    SECURITY_REVIEW = "security_review"
    SCOPE_EXPANSION = "scope_expansion"
    POLICY_CONFLICT = "policy_conflict"
    HUMAN_APPROVAL = "human_approval"


class SupervisorDecision(SchemaModel):
    decision_id: UUID4
    packet_id: UUID4
    source_revision: GitObjectId
    decision_kind: SupervisorDecisionKind
    diagnosis: LongText
    allowed_task_ids: tuple[UUID4, ...] = Field(default=(), max_length=256)
    allowed_acceptance_changes: tuple[AcceptanceCriterion, ...] = Field(default=(), max_length=128)
    proposed_replan_operations: tuple[ReplanOperation, ...] = Field(default=(), max_length=256)
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)
    safety_flags: tuple[SafetyFlag, ...] = Field(default=(), max_length=16)
    response_id: ShortText

    @model_validator(mode="after")
    def decision_is_consistent(self) -> "SupervisorDecision":
        if len(self.allowed_task_ids) != len(set(self.allowed_task_ids)):
            raise ValueError("allowed_task_ids must be unique")
        if len(self.safety_flags) != len(set(self.safety_flags)):
            raise ValueError("safety_flags must be unique")
        if self.decision_kind is not SupervisorDecisionKind.REPLAN and self.proposed_replan_operations:
            raise ValueError("only a replan decision may contain replan operations")
        return self
