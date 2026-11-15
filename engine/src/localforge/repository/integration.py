"""Durable integration intents and their optimistic state transitions."""

from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from typing import Any, Callable, Iterator, Protocol
from uuid import UUID, uuid4

from pydantic import Field, UUID4, field_validator, model_validator

from localforge.domain._base import GitObjectId, SchemaModel, Sha256, ShortText, UtcDateTime
from localforge.domain.attempt import AttemptStatus
from localforge.domain.task import Task, TaskStatus, validate_task_transition
from localforge.errors import (
    ConcurrentUpdateError,
    GitCommandError,
    IntegrationConflictError,
    IntegrationVerificationError,
    InvalidTransitionError,
    PersistenceError,
    RepositoryDivergedError,
)
from localforge.observability.events import EventAppender, EventDraft
from localforge.persistence.store import StateStore
from localforge.persistence.sqlite import SQLiteStore, Transaction
from localforge.repository.exchange import CandidateBuilder, CandidateCommit, GitTreeReader


class IntegrationState(StrEnum):
    PREPARING = "preparing"
    VERIFYING = "verifying"
    READY = "ready"
    PUBLISHED = "published"
    REJECTED = "rejected"


INTEGRATION_TRANSITIONS: dict[IntegrationState, frozenset[IntegrationState]] = {
    IntegrationState.PREPARING: frozenset(
        {IntegrationState.VERIFYING, IntegrationState.REJECTED}
    ),
    IntegrationState.VERIFYING: frozenset(
        {IntegrationState.READY, IntegrationState.REJECTED}
    ),
    IntegrationState.READY: frozenset({IntegrationState.PUBLISHED}),
    IntegrationState.PUBLISHED: frozenset(),
    IntegrationState.REJECTED: frozenset(),
}


def validate_integration_transition(
    current: IntegrationState, target: IntegrationState
) -> None:
    if target not in INTEGRATION_TRANSITIONS[current]:
        raise InvalidTransitionError(
            f"integration transition {current.value} -> {target.value} is invalid"
        )


class IntegrationRecord(SchemaModel):
    id: UUID4
    project_id: UUID4
    task_id: UUID4
    candidate_sha: GitObjectId
    expected_old_sha: GitObjectId
    trial_sha: GitObjectId | None = None
    published_sha: GitObjectId | None = None
    operation_key: ShortText
    state: IntegrationState
    verification_ids: tuple[UUID4, ...] = Field(default=(), max_length=64)
    version: int = Field(ge=0)
    created_at: UtcDateTime
    updated_at: UtcDateTime

    @field_validator("verification_ids")
    @classmethod
    def verification_ids_are_unique(cls, value: tuple[UUID, ...]) -> tuple[UUID, ...]:
        if len(value) != len(set(value)):
            raise ValueError("verification_ids must be unique")
        return value

    @model_validator(mode="after")
    def evidence_matches_state(self) -> "IntegrationRecord":
        if self.updated_at < self.created_at:
            raise ValueError("updated_at must not precede created_at")
        if self.state is IntegrationState.PREPARING and (
            self.trial_sha is not None or self.verification_ids
        ):
            raise ValueError("preparing integration cannot contain trial or verification evidence")
        if self.state in {
            IntegrationState.VERIFYING,
            IntegrationState.READY,
            IntegrationState.PUBLISHED,
        } and self.trial_sha is None:
            raise ValueError(f"{self.state.value} integration requires trial_sha")
        if (
            self.state in {IntegrationState.READY, IntegrationState.PUBLISHED}
            and not self.verification_ids
        ):
            raise ValueError(f"{self.state.value} integration requires verification_ids")
        if self.state is IntegrationState.PUBLISHED:
            if self.published_sha != self.trial_sha:
                raise ValueError("published_sha must equal trial_sha for a published integration")
        elif self.published_sha is not None:
            raise ValueError("only a published integration may contain published_sha")
        return self


class IntegrationStore:
    """Persist immutable integration provenance and validated lifecycle updates."""

    def __init__(self, database: SQLiteStore) -> None:
        self.database = database

    @contextmanager
    def _write(self, transaction: Transaction | None) -> Iterator[Transaction]:
        if transaction is not None:
            self.database.require_transaction(transaction)
            yield transaction
            return
        with self.database.transaction() as owned:
            yield owned

    def create(
        self,
        record: IntegrationRecord,
        *,
        transaction: Transaction | None = None,
    ) -> IntegrationRecord:
        if record.state is not IntegrationState.PREPARING or record.version != 0:
            raise ValueError("new integration must start in PREPARING at version 0")
        if record.created_at != record.updated_at:
            raise ValueError("new integration timestamps must be equal")

        with self._write(transaction) as tx:
            existing_row = tx.execute(
                "SELECT * FROM integrations WHERE operation_key=?",
                (record.operation_key,),
            ).fetchone()
            if existing_row is not None:
                existing = self._from_row(existing_row)
                self._require_same_operation(existing, record)
                return existing

            tx.execute(
                """
                INSERT INTO integrations(
                    id, project_id, task_id, candidate_sha, expected_old_sha,
                    trial_sha, published_sha, operation_key, state,
                    verification_ids_json, version, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                self._values(record),
            )
        return record

    def get(
        self,
        integration_id: UUID,
        *,
        transaction: Transaction | None = None,
    ) -> IntegrationRecord | None:
        if transaction is not None:
            self.database.require_transaction(transaction)
            row = transaction.execute(
                "SELECT * FROM integrations WHERE id=?", (str(integration_id),)
            ).fetchone()
        else:
            row = self.database.fetch_one(
                "SELECT * FROM integrations WHERE id=?", (str(integration_id),)
            )
        return self._from_row(row) if row is not None else None

    def get_by_operation_key(
        self,
        operation_key: str,
        *,
        transaction: Transaction | None = None,
    ) -> IntegrationRecord | None:
        if transaction is not None:
            self.database.require_transaction(transaction)
            row = transaction.execute(
                "SELECT * FROM integrations WHERE operation_key=?", (operation_key,)
            ).fetchone()
        else:
            row = self.database.fetch_one(
                "SELECT * FROM integrations WHERE operation_key=?", (operation_key,)
            )
        return self._from_row(row) if row is not None else None

    def list_by_state(
        self, project_id: UUID, state: IntegrationState
    ) -> tuple[IntegrationRecord, ...]:
        rows = self.database.fetch_all(
            """
            SELECT * FROM integrations
            WHERE project_id=? AND state=?
            ORDER BY created_at, id
            """,
            (str(project_id), state.value),
        )
        return tuple(self._from_row(row) for row in rows)

    def save(
        self,
        record: IntegrationRecord,
        *,
        expected_version: int,
        transaction: Transaction | None = None,
    ) -> None:
        if record.version != expected_version + 1:
            raise ValueError("replacement integration version must equal expected_version + 1")

        with self._write(transaction) as tx:
            current_row = tx.execute(
                "SELECT * FROM integrations WHERE id=? AND version=?",
                (str(record.id), expected_version),
            ).fetchone()
            if current_row is None:
                raise ConcurrentUpdateError(
                    f"integration {record.id} no longer has expected version {expected_version}"
                )
            current = self._from_row(current_row)
            self._validate_replacement(current, record)
            cursor = tx.execute(
                """
                UPDATE integrations SET trial_sha=?, published_sha=?, state=?,
                    verification_ids_json=?, version=?, updated_at=?
                WHERE id=? AND version=?
                """,
                (
                    record.trial_sha,
                    record.published_sha,
                    record.state.value,
                    self._verification_json(record.verification_ids),
                    record.version,
                    self._timestamp(record.updated_at),
                    str(record.id),
                    expected_version,
                ),
            )
            if cursor.rowcount != 1:
                raise ConcurrentUpdateError(
                    f"integration {record.id} no longer has expected version {expected_version}"
                )

    @staticmethod
    def _require_same_operation(
        current: IntegrationRecord, requested: IntegrationRecord
    ) -> None:
        current_identity = (
            current.id,
            current.project_id,
            current.task_id,
            current.candidate_sha,
            current.expected_old_sha,
            current.operation_key,
            current.created_at,
        )
        requested_identity = (
            requested.id,
            requested.project_id,
            requested.task_id,
            requested.candidate_sha,
            requested.expected_old_sha,
            requested.operation_key,
            requested.created_at,
        )
        if current_identity != requested_identity:
            raise PersistenceError(
                "operation_key already identifies different integration provenance"
            )

    @staticmethod
    def _validate_replacement(
        current: IntegrationRecord, replacement: IntegrationRecord
    ) -> None:
        immutable_current = (
            current.id,
            current.project_id,
            current.task_id,
            current.candidate_sha,
            current.expected_old_sha,
            current.operation_key,
            current.created_at,
        )
        immutable_replacement = (
            replacement.id,
            replacement.project_id,
            replacement.task_id,
            replacement.candidate_sha,
            replacement.expected_old_sha,
            replacement.operation_key,
            replacement.created_at,
        )
        if immutable_current != immutable_replacement:
            raise ValueError("integration identity and provenance are immutable")
        validate_integration_transition(current.state, replacement.state)
        if current.trial_sha is not None and replacement.trial_sha != current.trial_sha:
            raise ValueError("integration trial_sha is immutable once assigned")
        if (
            replacement.verification_ids[: len(current.verification_ids)]
            != current.verification_ids
        ):
            raise ValueError("integration verification_ids are append-only")
        if (
            current.state is IntegrationState.READY
            and replacement.verification_ids != current.verification_ids
        ):
            raise ValueError("READY integration verification_ids are immutable")
        if replacement.updated_at < current.updated_at:
            raise ValueError("integration updated_at must not move backwards")

    @staticmethod
    def _verification_json(verification_ids: tuple[UUID, ...]) -> str:
        return json.dumps([str(item) for item in verification_ids], separators=(",", ":"))

    @classmethod
    def _values(cls, record: IntegrationRecord) -> tuple[object, ...]:
        return (
            str(record.id),
            str(record.project_id),
            str(record.task_id),
            record.candidate_sha,
            record.expected_old_sha,
            record.trial_sha,
            record.published_sha,
            record.operation_key,
            record.state.value,
            cls._verification_json(record.verification_ids),
            record.version,
            cls._timestamp(record.created_at),
            cls._timestamp(record.updated_at),
        )

    @staticmethod
    def _timestamp(value: Any) -> str:
        return value.isoformat().replace("+00:00", "Z")

    @staticmethod
    def _from_row(row: Any) -> IntegrationRecord:
        document = {
            "schema_version": 1,
            "id": row["id"],
            "project_id": row["project_id"],
            "task_id": row["task_id"],
            "candidate_sha": row["candidate_sha"],
            "expected_old_sha": row["expected_old_sha"],
            "trial_sha": row["trial_sha"],
            "published_sha": row["published_sha"],
            "operation_key": row["operation_key"],
            "state": row["state"],
            "verification_ids": json.loads(row["verification_ids_json"]),
            "version": row["version"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
        return IntegrationRecord.model_validate_json(
            json.dumps(document, sort_keys=True, separators=(",", ":"))
        )


class VerificationStatus(StrEnum):
    PASSED = "passed"
    FAILED = "failed"


class TrialCommit(SchemaModel):
    operation_id: UUID4
    integration_id: UUID4
    project_id: UUID4
    task_id: UUID4
    attempt_id: UUID4
    candidate_sha: GitObjectId
    expected_old_sha: GitObjectId
    trial_sha: GitObjectId
    tree_sha: GitObjectId
    created_at: UtcDateTime


class VerificationAttestation(SchemaModel):
    verification_id: UUID4
    integration_id: UUID4
    attempt_id: UUID4
    trial_sha: GitObjectId
    tree_sha: GitObjectId
    status: VerificationStatus
    policy_hash: Sha256
    environment_hash: Sha256
    verified_at: UtcDateTime


class IntegrationResult(SchemaModel):
    integration_id: UUID4
    project_id: UUID4
    task_id: UUID4
    attempt_id: UUID4
    candidate_sha: GitObjectId
    trial_sha: GitObjectId
    tree_sha: GitObjectId
    published_sha: GitObjectId
    verification_ids: tuple[UUID4, ...] = Field(min_length=1, max_length=64)
    recovered: bool = False


class TrialVerifier(Protocol):
    def __call__(self, trial: TrialCommit) -> VerificationAttestation: ...


class IntegrationPublisher:
    """Verify immutable trials, persist intent, and publish with a ref CAS."""

    def __init__(
        self,
        manager: Any,
        database: SQLiteStore,
        *,
        verifier: TrialVerifier,
        state_store: StateStore | None = None,
        event_appender: EventAppender | None = None,
        clock: Callable[[], datetime] | None = None,
        fault_hook: Callable[[str], None] | None = None,
    ) -> None:
        self.manager = manager
        self.database = database
        self.state_store = state_store or StateStore(database)
        self.integrations = IntegrationStore(database)
        self.events = event_appender or EventAppender(database)
        self.verifier = verifier
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._fault_hook = fault_hook or (lambda _boundary: None)

    def _now(self) -> datetime:
        value = self._clock()
        if value.tzinfo is None or value.utcoffset() is None:
            raise IntegrationVerificationError("integration clock must return an aware datetime")
        return value.astimezone(timezone.utc)

    def integrate(
        self,
        candidate: CandidateCommit,
        *,
        integration_id: UUID,
        operation_id: UUID,
    ) -> IntegrationResult:
        operation_key = f"integration:{operation_id.hex}"
        existing = self.integrations.get_by_operation_key(operation_key)
        if existing is not None:
            self._require_record_matches(existing, candidate, integration_id)
            if existing.state is IntegrationState.PUBLISHED:
                _, task = self._validate_candidate_state(candidate)
                if task.status is not TaskStatus.INTEGRATED:
                    raise IntegrationVerificationError(
                        "a published integration requires an integrated task"
                    )
                return self._result(existing, candidate, recovered=True)
            if existing.state is IntegrationState.READY:
                return self.reconcile(candidate, integration_id=integration_id)
            if existing.state is IntegrationState.REJECTED:
                raise IntegrationVerificationError("integration operation was already rejected")
        project, task = self._validate_candidate_state(candidate)
        if existing is None:
            if task.status is not TaskStatus.CANDIDATE:
                raise IntegrationVerificationError(
                    "a new integration operation requires a candidate task"
                )
        elif task.status is not TaskStatus.INTEGRATING:
            raise IntegrationVerificationError(
                "an in-flight integration operation requires an integrating task"
            )
        if existing is not None:
            record = existing
        else:
            now = self._now()
            record = IntegrationRecord(
                id=integration_id,
                project_id=candidate.project_id,
                task_id=candidate.task_id,
                candidate_sha=candidate.commit_sha,
                expected_old_sha=project.integration_tip,
                operation_key=operation_key,
                state=IntegrationState.PREPARING,
                version=0,
                created_at=now,
                updated_at=now,
            )
            with self.database.transaction() as transaction:
                self.integrations.create(record, transaction=transaction)
                if task.status is TaskStatus.CANDIDATE:
                    validate_task_transition(task.status, TaskStatus.INTEGRATING)
                    integrating = Task.model_validate(
                        {
                            **task.model_dump(),
                            "status": TaskStatus.INTEGRATING,
                            "version": task.version + 1,
                        }
                    )
                    dependencies = self.state_store.get_task_dependencies(
                        task.id, transaction=transaction
                    )
                    self.state_store.save_task(
                        integrating,
                        dependencies,
                        expected_version=task.version,
                        transaction=transaction,
                    )
                    task = integrating
            self._fault_hook("after_preparing")

        if record.state is IntegrationState.VERIFYING:
            if record.trial_sha is None:
                raise PersistenceError("VERIFYING integration has no trial SHA")
            trial = self._trial_from_record(record, candidate)
            verifying = record
        else:
            try:
                trial = self._prepare_trial(
                    candidate,
                    record,
                    operation_id=operation_id,
                )
            except IntegrationConflictError:
                self._reject(record, candidate, verification_id=None, reason="merge_conflict")
                raise
            verifying = IntegrationRecord(
                **{
                    **record.model_dump(),
                    "trial_sha": trial.trial_sha,
                    "state": IntegrationState.VERIFYING,
                    "version": record.version + 1,
                    "updated_at": self._now(),
                }
            )
            self.integrations.save(verifying, expected_version=record.version)
            self._fault_hook("after_verifying")
        attestation: VerificationAttestation | None = None
        try:
            attestation = self.verifier(trial)
            self._validate_attestation(trial, attestation)
        except Exception as exc:
            verification_id = (
                attestation.verification_id
                if isinstance(attestation, VerificationAttestation)
                else None
            )
            self._reject(
                verifying,
                candidate,
                verification_id=verification_id,
                reason="verification_failed",
            )
            if isinstance(exc, IntegrationVerificationError):
                raise
            raise IntegrationVerificationError(f"integration verifier failed: {exc}") from exc

        ready = IntegrationRecord(
            **{
                **verifying.model_dump(),
                "state": IntegrationState.READY,
                "verification_ids": (attestation.verification_id,),  # type: ignore[union-attr]
                "version": verifying.version + 1,
                "updated_at": self._now(),
            }
        )
        with self.database.transaction() as transaction:
            self.integrations.save(
                ready,
                expected_version=verifying.version,
                transaction=transaction,
            )
            self._append_event(
                ready,
                candidate,
                event_type="integration_intent_created",
                transaction=transaction,
                payload={
                    "candidate_sha": candidate.commit_sha,
                    "expected_old_sha": ready.expected_old_sha,
                    "trial_sha": ready.trial_sha,
                    "tree_sha": trial.tree_sha,
                    "verification_ids": [str(attestation.verification_id)],  # type: ignore[union-attr]
                },
            )
        self._fault_hook("after_ready")
        self._publish_ready(ready, project.integration_ref)
        self._fault_hook("after_ref_publication")
        return self._finalize(ready, candidate, trial.tree_sha, recovered=False)

    def reconcile(
        self,
        candidate: CandidateCommit,
        *,
        integration_id: UUID,
    ) -> IntegrationResult:
        record = self.integrations.get(integration_id)
        if record is None:
            raise IntegrationVerificationError(
                "no durable integration intent exists; publication cannot be inferred"
            )
        self._require_record_matches(record, candidate, integration_id)
        if record.state is IntegrationState.PUBLISHED:
            _, task = self._validate_candidate_state(candidate)
            if task.status is not TaskStatus.INTEGRATED:
                raise IntegrationVerificationError(
                    "a published integration requires an integrated task"
                )
            return self._result(record, candidate, recovered=True)
        _, task = self._validate_candidate_state(candidate, allow_ref_ahead=True)
        if record.state is not IntegrationState.READY or record.trial_sha is None:
            raise IntegrationVerificationError("integration has no durable READY intent")
        if task.status is not TaskStatus.INTEGRATING:
            raise IntegrationVerificationError(
                "a ready integration requires an integrating task"
            )
        project = self.state_store.get_project(candidate.project_id)
        if project is None:
            raise PersistenceError("integration project does not exist")
        observed = self.manager.read_ref(project.integration_ref)
        tree_sha = GitTreeReader(self.manager).tree_sha(record.trial_sha)
        if observed == record.trial_sha:
            return self._finalize(record, candidate, tree_sha, recovered=True)
        if observed != record.expected_old_sha:
            raise RepositoryDivergedError(
                "integration ref matches neither the durable old nor trial SHA"
            )
        trial = TrialCommit(
            operation_id=self._operation_uuid(record.operation_key),
            integration_id=record.id,
            project_id=record.project_id,
            task_id=record.task_id,
            attempt_id=candidate.attempt_id,
            candidate_sha=record.candidate_sha,
            expected_old_sha=record.expected_old_sha,
            trial_sha=record.trial_sha,
            tree_sha=tree_sha,
            created_at=record.updated_at,
        )
        attestation = self.verifier(trial)
        self._validate_attestation(trial, attestation)
        self._publish_ready(record, project.integration_ref)
        self._fault_hook("after_ref_publication")
        return self._finalize(record, candidate, tree_sha, recovered=True)

    def _validate_candidate_state(
        self, candidate: CandidateCommit, *, allow_ref_ahead: bool = False
    ):
        repository = self.manager.require_admitted()
        project = self.state_store.get_project(candidate.project_id)
        task = self.state_store.get_task(candidate.task_id)
        attempt = self.state_store.get_attempt(candidate.attempt_id)
        if project is None or task is None or attempt is None:
            raise PersistenceError("candidate project, task, or attempt does not exist")
        if Path(project.repository_path).resolve() != repository.root:
            raise IntegrationVerificationError("project belongs to another repository")
        if task.project_id != project.id or attempt.task_id != task.id:
            raise IntegrationVerificationError("candidate provenance does not match persisted state")
        if task.base_sha != candidate.base_revision or task.candidate_sha != candidate.commit_sha:
            raise IntegrationVerificationError("candidate SHA or original base differs from task state")
        if task.status not in {TaskStatus.CANDIDATE, TaskStatus.INTEGRATING, TaskStatus.INTEGRATED}:
            raise IntegrationVerificationError("task is not in an integration state")
        if attempt.candidate_ref != candidate.candidate_ref:
            raise IntegrationVerificationError("attempt does not own the candidate ref")
        if attempt.status is not AttemptStatus.PASSED:
            raise IntegrationVerificationError("candidate attempt has not passed")
        if attempt.base_sha != candidate.source_revision:
            raise IntegrationVerificationError("candidate source revision differs from attempt state")
        if attempt.input_manifest_hash != candidate.source_manifest_hash:
            raise IntegrationVerificationError(
                "candidate source manifest differs from attempt state"
            )
        if self.manager.read_ref(candidate.candidate_ref) != candidate.commit_sha:
            raise IntegrationVerificationError("candidate ref changed before integration")
        CandidateBuilder(self.manager)._verify_commit(
            candidate.commit_sha,
            tree_sha=candidate.tree_sha,
            parent_sha=candidate.base_revision,
        )
        observed_tip = self.manager.read_ref(project.integration_ref)
        if observed_tip != project.integration_tip and not allow_ref_ahead:
            raise RepositoryDivergedError("project integration tip differs from its Git ref")
        self.manager.ensure_ref_unchecked_out(project.integration_ref)
        return project, task

    def _trial_from_record(
        self, record: IntegrationRecord, candidate: CandidateCommit
    ) -> TrialCommit:
        if record.trial_sha is None:
            raise PersistenceError("durable integration trial SHA is missing")
        return TrialCommit(
            operation_id=self._operation_uuid(record.operation_key),
            integration_id=record.id,
            project_id=record.project_id,
            task_id=record.task_id,
            attempt_id=candidate.attempt_id,
            candidate_sha=record.candidate_sha,
            expected_old_sha=record.expected_old_sha,
            trial_sha=record.trial_sha,
            tree_sha=GitTreeReader(self.manager).tree_sha(record.trial_sha),
            created_at=record.updated_at,
        )

    def _prepare_trial(
        self,
        candidate: CandidateCommit,
        record: IntegrationRecord,
        *,
        operation_id: UUID,
    ) -> TrialCommit:
        repository = self.manager.require_admitted()
        if candidate.base_revision == record.expected_old_sha:
            trial_sha = candidate.commit_sha
            tree_sha = candidate.tree_sha
        else:
            ancestor = self.manager.plumbing(
                repository,
                ["merge-base", "--is-ancestor", candidate.base_revision, record.expected_old_sha],
                check=False,
            )
            if ancestor.returncode != 0:
                raise RepositoryDivergedError(
                    "candidate base is not an ancestor of the integration tip"
                )
            merged = self.manager.plumbing(
                repository,
                [
                    "merge-tree",
                    "--write-tree",
                    "--no-messages",
                    "--merge-base",
                    candidate.base_revision,
                    record.expected_old_sha,
                    candidate.commit_sha,
                ],
                check=False,
            )
            if merged.returncode == 1:
                raise IntegrationConflictError("candidate conflicts with the current integration tip")
            if merged.returncode != 0:
                detail = merged.stderr.decode("utf-8", errors="replace")[-2048:]
                raise GitCommandError(f"Git could not create an integration trial: {detail}")
            lines = merged.stdout.decode("ascii").splitlines()
            if not lines:
                raise GitCommandError("Git merge-tree returned no trial tree")
            tree_sha = lines[0].strip()
            message = (
                "LocalForge integration trial\n\n"
                f"integration {record.id.hex}\n"
                f"operation {operation_id.hex}\n"
            ).encode("ascii")
            trial_sha = self.manager.plumbing(
                repository,
                ["commit-tree", tree_sha, "-p", record.expected_old_sha],
                input_bytes=message,
                environment=self.manager.identity_environment_at(self._now()),
            ).stdout.decode("ascii").strip()
        observed_tree = GitTreeReader(self.manager).tree_sha(trial_sha)
        if observed_tree != tree_sha:
            raise IntegrationVerificationError("trial commit tree does not match its expected tree")
        return TrialCommit(
            operation_id=operation_id,
            integration_id=record.id,
            project_id=record.project_id,
            task_id=record.task_id,
            attempt_id=candidate.attempt_id,
            candidate_sha=candidate.commit_sha,
            expected_old_sha=record.expected_old_sha,
            trial_sha=trial_sha,
            tree_sha=tree_sha,
            created_at=self._now(),
        )

    @staticmethod
    def _validate_attestation(
        trial: TrialCommit, attestation: VerificationAttestation
    ) -> None:
        if (
            attestation.integration_id,
            attestation.attempt_id,
            attestation.trial_sha,
            attestation.tree_sha,
        ) != (
            trial.integration_id,
            trial.attempt_id,
            trial.trial_sha,
            trial.tree_sha,
        ):
            raise IntegrationVerificationError("verification evidence is bound to another trial")
        if attestation.status is not VerificationStatus.PASSED:
            raise IntegrationVerificationError("integration verification did not pass")

    def _publish_ready(self, record: IntegrationRecord, integration_ref: str) -> None:
        assert record.trial_sha is not None
        try:
            self.manager.update_ref(
                integration_ref,
                record.trial_sha,
                record.expected_old_sha,
                message=f"localforge: publish integration {record.id.hex}",
            )
        except GitCommandError:
            observed = self.manager.read_ref(integration_ref)
            if observed == record.trial_sha:
                return
            if observed != record.expected_old_sha:
                raise RepositoryDivergedError("integration ref changed during CAS publication")
            raise

    def _finalize(
        self,
        ready: IntegrationRecord,
        candidate: CandidateCommit,
        tree_sha: str,
        *,
        recovered: bool,
    ) -> IntegrationResult:
        latest = self.integrations.get(ready.id)
        if latest is None:
            raise PersistenceError("durable integration intent disappeared")
        if latest.state is IntegrationState.PUBLISHED:
            return self._result(latest, candidate, recovered=True)
        project = self.state_store.get_project(candidate.project_id)
        task = self.state_store.get_task(candidate.task_id)
        if project is None or task is None or ready.trial_sha is None:
            raise PersistenceError("integration finalization state is incomplete")
        if self.manager.read_ref(project.integration_ref) != ready.trial_sha:
            raise RepositoryDivergedError("integration ref is not at the verified trial")
        published = IntegrationRecord(
            **{
                **ready.model_dump(),
                "state": IntegrationState.PUBLISHED,
                "published_sha": ready.trial_sha,
                "version": ready.version + 1,
                "updated_at": self._now(),
            }
        )
        validate_task_transition(task.status, TaskStatus.INTEGRATED)
        integrated_task = Task.model_validate(
            {
                **task.model_dump(),
                "status": TaskStatus.INTEGRATED,
                "integrated_sha": ready.trial_sha,
                "active_attempt_id": None,
                "version": task.version + 1,
            }
        )
        integrated_project = type(project).model_validate(
            {
                **project.model_dump(),
                "integration_tip": ready.trial_sha,
                "version": project.version + 1,
                "updated_at": self._now(),
            }
        )
        dependencies = self.state_store.get_task_dependencies(task.id)
        with self.database.transaction() as transaction:
            current = self.integrations.get(ready.id, transaction=transaction)
            if current is None:
                raise PersistenceError("durable integration intent disappeared")
            if current.state is IntegrationState.PUBLISHED:
                return self._result(current, candidate, recovered=True)
            if current != ready:
                raise ConcurrentUpdateError("durable integration intent changed before finalization")
            self.integrations.save(
                published,
                expected_version=ready.version,
                transaction=transaction,
            )
            self.state_store.save_task(
                integrated_task,
                dependencies,
                expected_version=task.version,
                transaction=transaction,
            )
            self.state_store.save_project(
                integrated_project,
                expected_version=project.version,
                transaction=transaction,
            )
            self._append_event(
                published,
                candidate,
                event_type="integration_published",
                transaction=transaction,
                payload={
                    "candidate_sha": candidate.commit_sha,
                    "published_sha": ready.trial_sha,
                    "tree_sha": tree_sha,
                },
            )
        return self._result(published, candidate, recovered=recovered, tree_sha=tree_sha)

    def _reject(
        self,
        record: IntegrationRecord,
        candidate: CandidateCommit,
        *,
        verification_id: UUID | None,
        reason: str,
    ) -> None:
        task = self.state_store.get_task(candidate.task_id)
        if task is None:
            raise PersistenceError("integration task disappeared")
        rejected = IntegrationRecord(
            **{
                **record.model_dump(),
                "state": IntegrationState.REJECTED,
                "verification_ids": ((verification_id,) if verification_id else ()),
                "version": record.version + 1,
                "updated_at": self._now(),
            }
        )
        dependencies = self.state_store.get_task_dependencies(task.id)
        with self.database.transaction() as transaction:
            self.integrations.save(
                rejected,
                expected_version=record.version,
                transaction=transaction,
            )
            if task.status is TaskStatus.INTEGRATING:
                validate_task_transition(task.status, TaskStatus.PENDING)
                pending = Task.model_validate(
                    {
                        **task.model_dump(),
                        "status": TaskStatus.PENDING,
                        "version": task.version + 1,
                    }
                )
                self.state_store.save_task(
                    pending,
                    dependencies,
                    expected_version=task.version,
                    transaction=transaction,
                )
            self._append_event(
                rejected,
                candidate,
                event_type="integration_rejected",
                transaction=transaction,
                payload={"reason": reason, "candidate_sha": candidate.commit_sha},
            )

    def _append_event(
        self,
        record: IntegrationRecord,
        candidate: CandidateCommit,
        *,
        event_type: str,
        transaction: Transaction,
        payload: dict[str, Any],
    ) -> None:
        self.events.append(
            EventDraft(
                event_id=uuid4(),
                project_id=record.project_id,
                task_id=record.task_id,
                attempt_id=candidate.attempt_id,
                entity_type="integration",
                entity_id=record.id,
                event_type=event_type,
                entity_version=record.version,
                occurred_at=self._now(),
                payload=payload,
            ),
            transaction=transaction,
        )

    @staticmethod
    def _require_record_matches(
        record: IntegrationRecord,
        candidate: CandidateCommit,
        integration_id: UUID,
    ) -> None:
        if (
            record.id,
            record.project_id,
            record.task_id,
            record.candidate_sha,
        ) != (
            integration_id,
            candidate.project_id,
            candidate.task_id,
            candidate.commit_sha,
        ):
            raise IntegrationVerificationError("integration operation provenance changed")

    @staticmethod
    def _operation_uuid(operation_key: str) -> UUID:
        try:
            return UUID(operation_key.removeprefix("integration:"))
        except ValueError as exc:
            raise PersistenceError("durable integration operation key is invalid") from exc

    def _result(
        self,
        record: IntegrationRecord,
        candidate: CandidateCommit,
        *,
        recovered: bool,
        tree_sha: str | None = None,
    ) -> IntegrationResult:
        if record.trial_sha is None or record.published_sha is None:
            raise PersistenceError("published integration evidence is incomplete")
        return IntegrationResult(
            integration_id=record.id,
            project_id=record.project_id,
            task_id=record.task_id,
            attempt_id=candidate.attempt_id,
            candidate_sha=record.candidate_sha,
            trial_sha=record.trial_sha,
            tree_sha=tree_sha or GitTreeReader(self.manager).tree_sha(record.trial_sha),
            published_sha=record.published_sha,
            verification_ids=record.verification_ids,
            recovered=recovered,
        )
