"""Derived readiness, scope lanes, and atomic M7 attempt claims."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from localforge.conductor.operations import next_local_attempt_kind
from localforge.domain.attempt import Attempt, AttemptKind, AttemptStatus
from localforge.domain.project import ProjectStatus
from localforge.domain.task import Task, TaskStatus, validate_task_transition
from localforge.persistence.store import StateStore
from localforge.security import path_is_within_scope

_SINGLE_LANE_NAMES = frozenset({
    "pyproject.toml", "uv.lock", "requirements.txt", "setup.py", "setup.cfg",
    "alembic.ini", "package.json", "package-lock.json",
})


def _single_lane(task: Task) -> bool:
    return any(
        path.casefold().split("/")[-1] in _SINGLE_LANE_NAMES
        or any(component.casefold() in {"migrations", "config"} for component in path.split("/"))
        for path in task.write_scope
    )


def scopes_conflict(left: Task, right: Task) -> bool:
    if _single_lane(left) or _single_lane(right):
        return True
    return any(
        path_is_within_scope(left_path, (right_path,))
        or path_is_within_scope(right_path, (left_path,))
        for left_path in left.write_scope for right_path in right.write_scope
    )


def derive_ready(tasks: tuple[Task, ...]) -> tuple[Task, ...]:
    """Only integrated prerequisites release pending tasks; no READY row exists."""

    by_id = {task.id: task for task in tasks}
    active = tuple(task for task in tasks if task.status is TaskStatus.ACTIVE)
    ready = []
    for task in tasks:
        if task.status is not TaskStatus.PENDING:
            continue
        if any(
            dependency not in by_id or by_id[dependency].status is not TaskStatus.INTEGRATED
            for dependency in task.dependency_ids
        ):
            continue
        if any(scopes_conflict(task, occupied) for occupied in active):
            continue
        ready.append(task)
    return tuple(ready)


@dataclass(frozen=True, slots=True)
class ClaimInput:
    """Prevalidated immutable input prepared before a short claim transaction."""

    input_manifest_hash: str
    workspace_path: Path
    attempt_id: UUID
    operation_id: UUID
    source_revision: str
    expected_integration_tip: str | None = None
    expected_task_version: int | None = None
    expected_previous_attempt_id: UUID | None = None
    expected_previous_version: int | None = None


class Scheduler:
    def __init__(
        self,
        store: StateStore,
        *,
        session_id: UUID,
        claim_inputs: Mapping[UUID, ClaimInput],
        clock: Callable[[], datetime] | None = None,
        logical_workers: int = 2,
        allow_guided_repairs: bool = False,
    ) -> None:
        if session_id.version != 4 or not 1 <= logical_workers <= 2:
            raise ValueError("invalid scheduler session or worker capacity")
        self.store = store
        self.allow_guided_repairs = allow_guided_repairs
        self.session_id = session_id
        self.claim_inputs = claim_inputs
        self.clock = clock or (lambda: datetime.now(UTC))
        self.logical_workers = logical_workers

    def _tasks(self, project_id: UUID, tx) -> tuple[tuple[Task, str], ...]:
        rows = tx.execute(
            "SELECT * FROM tasks WHERE project_id=? ORDER BY id", (str(project_id),)
        ).fetchall()
        result = []
        for row in rows:
            dependencies = tx.execute(
                "SELECT prerequisite_id FROM task_dependencies WHERE task_id=? ORDER BY position",
                (row["id"],),
            ).fetchall()
            task = StateStore._task_from_row(
                row, tuple(item["prerequisite_id"] for item in dependencies)
            )
            result.append((task, row["updated_at"]))
        return tuple(result)

    def claim_ready(self, project_id: UUID, limit: int) -> tuple[Attempt, ...]:
        if limit < 0:
            raise ValueError("claim limit must not be negative")
        if limit == 0:
            return ()
        # The callback is a pure lookup of tickets prepared before this call.
        # Git, model, and filesystem work must never run under BEGIN IMMEDIATE.
        with self.store.database.transaction() as tx:
            project_row = tx.execute("SELECT * FROM projects WHERE id=?", (str(project_id),)).fetchone()
            if project_row is None or project_row["status"] not in {
                ProjectStatus.READY.value, ProjectStatus.RUNNING.value,
            }:
                return ()
            entries = self._tasks(project_id, tx)
            tasks = tuple(task for task, _ in entries)
            active = [task for task in tasks if task.status is TaskStatus.ACTIVE]
            slots = min(limit, self.logical_workers - len(active))
            if slots <= 0:
                return ()
            base_sha = project_row["integration_tip"]
            ready_ids = {task.id for task in derive_ready(tasks)}
            ordered = sorted(
                ((task, updated) for task, updated in entries if task.id in ready_ids),
                key=lambda pair: (-pair[0].priority, pair[1], str(pair[0].id)),
            )
            claimed: list[Attempt] = []
            for task, _ in ordered:
                if len(claimed) >= slots or any(scopes_conflict(task, held) for held in active):
                    continue
                claim = self.claim_inputs.get(task.id)
                if claim is None:
                    continue
                if (claim.expected_integration_tip or claim.source_revision) != base_sha:
                    continue
                if claim.expected_task_version is not None and claim.expected_task_version != task.version:
                    continue
                if claim.attempt_id.version != 4 or claim.operation_id.version != 4:
                    raise ValueError("claim IDs must be UUID4")
                if len(claim.input_manifest_hash) != 64:
                    raise ValueError("claim input requires a SHA-256 manifest hash")
                ordinal = tx.execute(
                    "SELECT COUNT(*) FROM attempts WHERE task_id=?", (str(task.id),)
                ).fetchone()[0] + 1
                previous_rows = tx.execute(
                    "SELECT * FROM attempts WHERE task_id=? ORDER BY ordinal",
                    (str(task.id),),
                ).fetchall()
                history = tuple(StateStore._attempt_from_row(row) for row in previous_rows)
                previous = history[-1] if history else None
                if claim.expected_task_version is not None:
                    if (claim.expected_previous_attempt_id != (previous.id if previous else None)
                        or claim.expected_previous_version != (previous.version if previous else None)
                        or claim.source_revision != (history[0].base_sha if history else base_sha)):
                        continue
                from localforge.conductor.guidance import claim_kind, mark_claimed
                has_guidance, guided_kind = claim_kind(tx, StateStore._project_from_row(project_row),
                    task, previous, allowed=self.allow_guided_repairs)
                kind = guided_kind if has_guidance else (
                    next_local_attempt_kind(
                        history, previous.failure_class,
                        flaky_retry_allowed=task.validation_policy.allow_flaky_retry,
                    ) if previous and previous.failure_class else AttemptKind.INITIAL
                )
                if kind is None:
                    # A rejected final integration can leave a pending task
                    # whose local ladder is already exhausted. Settle it here
                    # so readiness cannot trigger endless preparation/claims.
                    validate_task_transition(task.status, TaskStatus.BLOCKED)
                    blocked = task.model_copy(update={
                        "status": TaskStatus.BLOCKED,
                        "active_attempt_id": None,
                        "version": task.version + 1,
                    })
                    self.store.save_task(
                        blocked, self.store.get_task_dependencies(task.id, transaction=tx),
                        expected_version=task.version, transaction=tx,
                    )
                    continue
                now = self.clock()
                attempt = Attempt(
                    id=claim.attempt_id, task_id=task.id, ordinal=ordinal,
                    kind=kind, previous_attempt_id=previous.id if previous else None,
                    base_sha=claim.source_revision,
                    input_manifest_hash=claim.input_manifest_hash,
                    workspace_path=str(claim.workspace_path.resolve()),
                    session_id=self.session_id, status=AttemptStatus.PREPARING,
                    created_at=now,
                )
                self.store.create_attempt(attempt, transaction=tx)
                if kind is AttemptKind.SUPERVISOR_REPAIR:
                    mark_claimed(tx,task,attempt)
                updated_task = task.model_copy(update={
                    "status": TaskStatus.ACTIVE,
                    "active_attempt_id": attempt.id,
                    "base_sha": claim.source_revision,
                    "version": task.version + 1,
                })
                self.store.save_task(
                    updated_task, self.store.get_task_dependencies(task.id, transaction=tx),
                    expected_version=task.version, transaction=tx,
                )
                claimed.append(attempt)
                active.append(updated_task)
            if claimed and project_row["status"] == ProjectStatus.READY.value:
                created = datetime.fromisoformat(project_row["created_at"])
                updated = max(self.clock(), created)
                tx.execute(
                    "UPDATE projects SET status=?, version=version+1, updated_at=? WHERE id=? AND version=?",
                    (ProjectStatus.RUNNING.value, updated.isoformat().replace("+00:00", "Z"),
                     str(project_id), project_row["version"]),
                )
            return tuple(claimed)
