"""Task contracts, dependencies and lifecycle."""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field, UUID4, field_validator, model_validator

from localforge.domain._base import GitObjectId, LongText, RelativePath, SchemaModel, ShortText
from localforge.errors import InvalidTransitionError


class TaskKind(StrEnum):
    IMPLEMENTATION = "implementation"
    TEST = "test"
    DOCUMENTATION = "documentation"
    REPAIR = "repair"
    INTEGRATION = "integration"


class TaskStatus(StrEnum):
    PENDING = "pending"
    ACTIVE = "active"
    BLOCKED = "blocked"
    CANDIDATE = "candidate"
    INTEGRATING = "integrating"
    INTEGRATED = "integrated"
    FAILED = "failed"
    CANCELLED = "cancelled"


class DependencyType(StrEnum):
    COMPLETION = "completion"
    ARTIFACT = "artifact"


TASK_TRANSITIONS: dict[TaskStatus, frozenset[TaskStatus]] = {
    TaskStatus.PENDING: frozenset({TaskStatus.ACTIVE, TaskStatus.BLOCKED}),
    TaskStatus.ACTIVE: frozenset(
        {TaskStatus.CANDIDATE, TaskStatus.PENDING, TaskStatus.BLOCKED, TaskStatus.FAILED, TaskStatus.CANCELLED}
    ),
    TaskStatus.CANDIDATE: frozenset({TaskStatus.INTEGRATING}),
    TaskStatus.INTEGRATING: frozenset(
        {TaskStatus.INTEGRATED, TaskStatus.PENDING, TaskStatus.FAILED, TaskStatus.BLOCKED}
    ),
    TaskStatus.BLOCKED: frozenset({TaskStatus.PENDING}),
    TaskStatus.INTEGRATED: frozenset(),
    TaskStatus.FAILED: frozenset(),
    TaskStatus.CANCELLED: frozenset(),
}


def validate_task_transition(current: TaskStatus, target: TaskStatus) -> None:
    if target not in TASK_TRANSITIONS[current]:
        raise InvalidTransitionError(f"task transition {current.value} -> {target.value} is invalid")


class AcceptanceCriterion(SchemaModel):
    id: ShortText
    description: LongText
    required: bool = True


class TaskContract(SchemaModel):
    objective: LongText
    constraints: tuple[LongText, ...] = Field(default=(), max_length=64)
    expected_output: LongText


class ValidationPolicy(SchemaModel):
    required_command_ids: tuple[ShortText, ...] = Field(min_length=1, max_length=64)
    allow_flaky_retry: bool = False
    timeout_seconds: int = Field(default=900, ge=1, le=86_400)


class TaskDependency(SchemaModel):
    project_id: UUID4
    task_id: UUID4
    prerequisite_task_id: UUID4
    dependency_type: DependencyType = DependencyType.COMPLETION

    @model_validator(mode="after")
    def no_self_dependency(self) -> "TaskDependency":
        if self.task_id == self.prerequisite_task_id:
            raise ValueError("a task cannot depend on itself")
        return self


class Task(SchemaModel):
    id: UUID4
    project_id: UUID4
    parent_id: UUID4 | None = None
    kind: TaskKind
    description: LongText
    priority: int = Field(ge=0, le=1_000_000)
    contract: TaskContract
    acceptance_criteria: tuple[AcceptanceCriterion, ...] = Field(min_length=1, max_length=128)
    relevant_paths: tuple[RelativePath, ...] = Field(default=(), max_length=256)
    relevant_symbols: tuple[ShortText, ...] = Field(default=(), max_length=256)
    write_scope: tuple[RelativePath, ...] = Field(min_length=1, max_length=256)
    validation_policy: ValidationPolicy
    dependency_ids: tuple[UUID4, ...] = Field(default=(), max_length=256)
    next_action: LongText | None = None
    base_sha: GitObjectId
    candidate_sha: GitObjectId | None = None
    integrated_sha: GitObjectId | None = None
    active_attempt_id: UUID4 | None = None
    status: TaskStatus
    version: int = Field(ge=0)

    @field_validator("relevant_paths", "relevant_symbols", "write_scope", "dependency_ids")
    @classmethod
    def unique_items(cls, value: tuple[object, ...]) -> tuple[object, ...]:
        if len(value) != len(set(value)):
            raise ValueError("items must be unique")
        return value

    @model_validator(mode="after")
    def state_is_consistent(self) -> "Task":
        if self.parent_id == self.id or self.id in self.dependency_ids:
            raise ValueError("task relationships must not reference the task itself")
        if self.status is TaskStatus.ACTIVE and self.active_attempt_id is None:
            raise ValueError("active task requires active_attempt_id")
        if self.status is not TaskStatus.ACTIVE and self.active_attempt_id is not None:
            raise ValueError("only an active task may have active_attempt_id")
        if self.status in {TaskStatus.CANDIDATE, TaskStatus.INTEGRATING} and self.candidate_sha is None:
            raise ValueError("candidate and integrating tasks require candidate_sha")
        if self.status is TaskStatus.INTEGRATED and self.integrated_sha is None:
            raise ValueError("integrated task requires integrated_sha")
        return self
