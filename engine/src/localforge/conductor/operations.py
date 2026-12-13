"""Session-fenced attempt transitions and deterministic local recovery policy."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID

from localforge.conductor.reducer import AttemptCompletion, completion_is_current
from localforge.domain.attempt import (
    Attempt,
    AttemptKind,
    AttemptStatus,
    FailureClass,
    validate_attempt_transition,
)
from localforge.domain.task import Task, TaskStatus, validate_task_transition
from localforge.persistence.store import StateStore


class CompletionDisposition(StrEnum):
    ACCEPTED = "accepted"
    IGNORED = "ignored"


@dataclass(frozen=True, slots=True)
class CompletionOutcome:
    disposition: CompletionDisposition
    task: Task | None = None
    attempt: Attempt | None = None


def next_local_attempt_kind(
    attempts: tuple[Attempt, ...], failure_class: FailureClass,
    *, flaky_retry_allowed: bool = False,
) -> AttemptKind | None:
    """Use bounded local recovery before any later M9 escalation decision."""

    if any(item.kind is AttemptKind.SUPERVISOR_REPAIR for item in attempts):
        return None
    if failure_class in {FailureClass.POLICY, FailureClass.PROTOCOL, FailureClass.UNKNOWN}:
        return None
    if failure_class is FailureClass.ENVIRONMENT:
        return AttemptKind.INITIAL if not any(
            item.failure_class is FailureClass.ENVIRONMENT for item in attempts[:-1]
        ) else None
    if failure_class is FailureClass.TIMEOUT and not flaky_retry_allowed:
        return None
    if failure_class in {FailureClass.IMPLEMENTATION, FailureClass.VERIFICATION,
                         FailureClass.TIMEOUT, FailureClass.INTEGRATION}:
        kinds = {item.kind for item in attempts}
        if AttemptKind.LOCAL_REPAIR not in kinds:
            return AttemptKind.LOCAL_REPAIR
        if AttemptKind.REVIEW_REPAIR not in kinds:
            return AttemptKind.REVIEW_REPAIR
    return None


class AttemptCoordinator:
    def __init__(self, store: StateStore, *, conductor_session_id: UUID) -> None:
        if conductor_session_id.version != 4:
            raise ValueError("conductor session must be UUID4")
        self.store = store
        self.conductor_session_id = conductor_session_id

    def advance(self, attempt_id: UUID, target: AttemptStatus) -> Attempt:
        """Advance a live attempt under its immutable session fence."""

        with self.store.database.transaction() as tx:
            row = tx.execute("SELECT * FROM attempts WHERE id=?", (str(attempt_id),)).fetchone()
            if row is None:
                raise ValueError("attempt does not exist")
            attempt = StateStore._attempt_from_row(row)
            if attempt.session_id != self.conductor_session_id:
                raise ValueError("attempt belongs to another conductor session")
            validate_attempt_transition(attempt.status, target)
            now = datetime.now(UTC)
            updated = attempt.model_copy(update={
                "status": target,
                "started_at": attempt.started_at or now,
                "finished_at": now if target in {
                    AttemptStatus.PASSED, AttemptStatus.FAILED,
                    AttemptStatus.INTERRUPTED, AttemptStatus.CANCELLED,
                } else None,
                "version": attempt.version + 1,
            })
            self.store.save_attempt(
                updated, expected_version=attempt.version,
                expected_session_id=self.conductor_session_id, transaction=tx,
            )
            return updated

    def stop(self, attempt_id: UUID, *, cancelled: bool) -> CompletionOutcome:
        """Fence a live attempt and release its task after pause or cancellation."""

        with self.store.database.transaction() as tx:
            attempt_row = tx.execute("SELECT * FROM attempts WHERE id=?", (str(attempt_id),)).fetchone()
            if attempt_row is None:
                return CompletionOutcome(CompletionDisposition.IGNORED)
            attempt = StateStore._attempt_from_row(attempt_row)
            task_row = tx.execute("SELECT * FROM tasks WHERE id=?", (str(attempt.task_id),)).fetchone()
            if task_row is None:
                return CompletionOutcome(CompletionDisposition.IGNORED)
            dependencies = self.store.get_task_dependencies(attempt.task_id, transaction=tx)
            task = StateStore._task_from_row(
                task_row, tuple(str(item.prerequisite_task_id) for item in dependencies)
            )
            if attempt.session_id != self.conductor_session_id or task.active_attempt_id != attempt.id:
                return CompletionOutcome(CompletionDisposition.IGNORED)
            target_attempt = AttemptStatus.CANCELLED if cancelled else AttemptStatus.INTERRUPTED
            target_task = TaskStatus.CANCELLED if cancelled else TaskStatus.PENDING
            validate_attempt_transition(attempt.status, target_attempt)
            validate_task_transition(task.status, target_task)
            now = datetime.now(UTC)
            next_attempt = attempt.model_copy(update={
                "status": target_attempt, "started_at": attempt.started_at or now,
                "finished_at": now, "version": attempt.version + 1,
            })
            next_task = task.model_copy(update={
                "status": target_task, "active_attempt_id": None,
                "version": task.version + 1,
            })
            self.store.save_attempt(
                next_attempt, expected_version=attempt.version,
                expected_session_id=self.conductor_session_id, transaction=tx,
            )
            self.store.save_task(
                next_task, dependencies, expected_version=task.version, transaction=tx,
            )
            return CompletionOutcome(CompletionDisposition.ACCEPTED, next_task, next_attempt)

    def complete(
        self,
        completion: AttemptCompletion,
        *,
        candidate_sha: str | None = None,
        candidate_ref: str | None = None,
        failure_class: FailureClass | None = None,
        failure_detail: str | None = None,
    ) -> CompletionOutcome:
        """Accept one verified completion; stale messages have no state effect."""

        with self.store.database.transaction() as tx:
            attempt_row = tx.execute(
                "SELECT * FROM attempts WHERE id=?", (str(completion.attempt_id),)
            ).fetchone()
            if attempt_row is None:
                return CompletionOutcome(CompletionDisposition.IGNORED)
            attempt = StateStore._attempt_from_row(attempt_row)
            task_row = tx.execute("SELECT * FROM tasks WHERE id=?", (str(attempt.task_id),)).fetchone()
            if task_row is None:
                return CompletionOutcome(CompletionDisposition.IGNORED)
            dependencies = self.store.get_task_dependencies(attempt.task_id, transaction=tx)
            task = StateStore._task_from_row(
                task_row, tuple(str(item.prerequisite_task_id) for item in dependencies)
            )
            if not completion_is_current(
                completion, conductor_session_id=self.conductor_session_id,
                task=task, attempt=attempt,
            ) or attempt.session_id != self.conductor_session_id:
                return CompletionOutcome(CompletionDisposition.IGNORED)
            if attempt.status is not AttemptStatus.VERIFYING:
                raise ValueError("attempt completion requires VERIFYING state")
            if completion.status not in {AttemptStatus.PASSED, AttemptStatus.FAILED}:
                raise ValueError("completion must pass or fail")
            now = datetime.now(UTC)
            if completion.status is AttemptStatus.PASSED:
                if not candidate_sha or not candidate_ref:
                    raise ValueError("passing completion requires a verified candidate")
                validate_task_transition(task.status, TaskStatus.CANDIDATE)
                next_task_status = TaskStatus.CANDIDATE
                fingerprint = None
            else:
                if not failure_class or not failure_detail:
                    raise ValueError("failed completion needs typed failure evidence")
                fingerprint = hashlib.sha256(failure_detail.encode("utf-8")).hexdigest()
                attempts = tuple(StateStore._attempt_from_row(row) for row in tx.execute(
                    "SELECT * FROM attempts WHERE task_id=? ORDER BY ordinal", (str(task.id),)
                ).fetchall())
                repair = next_local_attempt_kind(
                    attempts, failure_class,
                    flaky_retry_allowed=task.validation_policy.allow_flaky_retry,
                )
                next_task_status = TaskStatus.PENDING if repair else TaskStatus.BLOCKED
                validate_task_transition(task.status, next_task_status)
            next_attempt = attempt.model_copy(update={
                "status": completion.status,
                "failure_class": failure_class,
                "failure_fingerprint": fingerprint,
                "candidate_ref": candidate_ref,
                "finished_at": now,
                "version": attempt.version + 1,
            })
            next_task = task.model_copy(update={
                "status": next_task_status,
                "active_attempt_id": None,
                "candidate_sha": candidate_sha if next_task_status is TaskStatus.CANDIDATE else None,
                "version": task.version + 1,
            })
            self.store.save_attempt(
                next_attempt, expected_version=attempt.version,
                expected_session_id=self.conductor_session_id, transaction=tx,
            )
            self.store.save_task(
                next_task, dependencies, expected_version=task.version, transaction=tx,
            )
            return CompletionOutcome(CompletionDisposition.ACCEPTED, next_task, next_attempt)
