"""Deterministic M7 plan compilation and fenced completion decisions."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID, uuid4

from localforge.domain.attempt import Attempt, AttemptStatus
from localforge.domain.project import Project
from localforge.domain.task import (
    AcceptanceCriterion,
    Task,
    TaskContract,
    TaskDependency,
    TaskKind,
    TaskStatus,
    ValidationPolicy,
)
from localforge.models.protocol import PlanAction
from localforge.security import validate_path_set


@dataclass(frozen=True, slots=True)
class CompiledPlan:
    tasks: tuple[Task, ...]
    dependencies: tuple[TaskDependency, ...]


class PlanCompiler:
    """Translate a validated proposal into conductor-owned task identities."""

    def __init__(self, uuid_factory: Callable[[], UUID] = uuid4) -> None:
        self.uuid_factory = uuid_factory

    def compile(
        self, project: Project, proposal: PlanAction, *, allowed_check_ids: tuple[str, ...]
    ) -> CompiledPlan:
        if len(allowed_check_ids) != len(set(allowed_check_ids)):
            raise ValueError("allowed check IDs must be unique")
        allowed = set(allowed_check_ids)
        ids = {draft.key: self.uuid_factory() for draft in proposal.tasks}
        if len(set(ids.values())) != len(ids) or any(value.version != 4 for value in ids.values()):
            raise ValueError("plan task IDs must be distinct UUID4 values")
        tasks: list[Task] = []
        dependencies: list[TaskDependency] = []
        for draft in proposal.tasks:
            if draft.priority < 0:
                raise ValueError("negative task priority is outside the M1 task contract")
            if not set(draft.required_check_ids) <= allowed:
                raise ValueError("plan requests a check outside the protected profile")
            validate_path_set(draft.write_scope)
            task_id = ids[draft.key]
            dependency_ids = tuple(ids[key] for key in draft.dependency_keys)
            tasks.append(Task(
                id=task_id,
                project_id=project.id,
                kind=TaskKind.IMPLEMENTATION,
                description=draft.description,
                priority=draft.priority,
                contract=TaskContract(
                    objective=draft.description,
                    expected_output=draft.title,
                ),
                acceptance_criteria=(AcceptanceCriterion(
                    id="required_checks",
                    description="All protected required checks pass",
                ),),
                write_scope=draft.write_scope,
                validation_policy=ValidationPolicy(required_command_ids=draft.required_check_ids),
                dependency_ids=dependency_ids,
                base_sha=project.integration_tip,
                status=TaskStatus.PENDING,
                version=0,
            ))
            dependencies.extend(
                TaskDependency(
                    project_id=project.id, task_id=task_id, prerequisite_task_id=prerequisite_id,
                ) for prerequisite_id in dependency_ids
            )
        return CompiledPlan(tuple(tasks), tuple(dependencies))


@dataclass(frozen=True, slots=True)
class AttemptCompletion:
    conductor_session_id: UUID
    attempt_id: UUID
    expected_task_version: int
    status: AttemptStatus


def completion_is_current(
    completion: AttemptCompletion,
    *, conductor_session_id: UUID,
    task: Task,
    attempt: Attempt,
) -> bool:
    """Ignore old-session, cancelled, or superseded completions."""

    return (
        completion.conductor_session_id == conductor_session_id
        and completion.attempt_id == attempt.id
        and task.active_attempt_id == attempt.id
        and task.version == completion.expected_task_version
        and task.status is TaskStatus.ACTIVE
        and attempt.status not in {
            AttemptStatus.PASSED,
            AttemptStatus.FAILED,
            AttemptStatus.INTERRUPTED,
            AttemptStatus.CANCELLED,
        }
    )
