"""Typed persistence operations over the serialized SQLite writer."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import UUID4, BaseModel, Field, JsonValue, model_validator

from localforge.domain._base import SchemaModel, ShortText, UtcDateTime
from localforge.domain.attempt import Attempt
from localforge.domain.events import BillingState
from localforge.domain.project import Project
from localforge.domain.task import Task, TaskDependency
from localforge.errors import (
    BudgetExceededError,
    ConcurrentUpdateError,
    PersistenceError,
)
from localforge.persistence.sqlite import SQLiteStore, Transaction


def _jsonable(value: object) -> object:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json", round_trip=True)
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_jsonable(item) for item in value]
    if isinstance(value, StrEnum):
        return value.value
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def _json(value: object) -> str:
    return json.dumps(
        _jsonable(value), sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False,
    )


def _utc_now_text() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _model_json(model_type: type[SchemaModel], document: Mapping[str, object]) -> SchemaModel:
    return model_type.model_validate_json(_json(document))


class BudgetReservationState(StrEnum):
    RESERVED = "reserved"
    SETTLED = "settled"
    RELEASED = "released"
    UNKNOWN = "unknown"


class BudgetRequest(SchemaModel):
    reservation_id: UUID4
    project_id: UUID4
    task_id: UUID4 | None = None
    request_key: ShortText
    reserved_input_tokens: int = Field(ge=0, le=1_000_000)
    reserved_output_tokens: int = Field(ge=0, le=100_000)
    reserved_cost_microusd: int = Field(ge=0, le=100_000_000_000)


class BudgetCaps(SchemaModel):
    max_calls_per_project: int = Field(ge=0, le=100_000)
    max_input_tokens_per_call: int = Field(ge=0, le=1_000_000)
    max_output_tokens_per_call: int = Field(ge=0, le=100_000)
    max_project_cost_microusd: int = Field(ge=0, le=100_000_000_000)
    max_global_cost_microusd_per_day: int = Field(ge=0, le=1_000_000_000_000)


class BudgetReservation(SchemaModel):
    id: UUID4
    project_id: UUID4
    task_id: UUID4 | None = None
    request_key: ShortText
    reserved_input_tokens: int = Field(ge=0)
    reserved_output_tokens: int = Field(ge=0)
    reserved_cost_microusd: int = Field(ge=0)
    actual_cost_microusd: int | None = Field(default=None, ge=0)
    state: BudgetReservationState
    day_utc: date
    version: int = Field(ge=0)
    created_at: UtcDateTime
    updated_at: UtcDateTime


class ModelCallRecord(SchemaModel):
    id: UUID4
    project_id: UUID4
    task_id: UUID4 | None = None
    attempt_id: UUID4 | None = None
    reservation_id: UUID4 | None = None
    role: ShortText
    provider: ShortText
    model: ShortText
    request_key: ShortText
    provider_response_id: ShortText | None = None
    reserved_input_tokens: int = Field(ge=0)
    reserved_output_tokens: int = Field(ge=0)
    reserved_cost_microusd: int = Field(ge=0)
    usage: dict[str, JsonValue] | None = None
    price_snapshot: dict[str, JsonValue]
    billing_state: BillingState
    version: int = Field(ge=0)
    created_at: UtcDateTime
    updated_at: UtcDateTime

    @model_validator(mode="after")
    def timestamps_are_ordered(self) -> ModelCallRecord:
        if self.updated_at < self.created_at:
            raise ValueError("updated_at must not precede created_at")
        return self


class BillingUpdate(SchemaModel):
    provider_response_id: ShortText | None = None
    usage: dict[str, JsonValue] | None = None
    actual_cost_microusd: int | None = Field(default=None, ge=0)
    state: BillingState


class StateStore:
    """Typed repository for state rows; all mutations use short transactions."""

    def __init__(
        self,
        database: SQLiteStore,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.database = database
        self._clock = clock or (lambda: datetime.now(UTC))

    def _now(self) -> datetime:
        value = self._clock()
        if value.tzinfo is None or value.utcoffset() is None:
            raise PersistenceError("StateStore clock must return a timezone-aware datetime")
        return value.astimezone(UTC)

    @contextmanager
    def _write(self, transaction: Transaction | None) -> Iterator[Transaction]:
        if transaction is not None:
            self.database.require_transaction(transaction)
            yield transaction
            return
        with self.database.transaction() as owned:
            yield owned

    def create_project(
        self,
        project: Project,
        *,
        plan: Mapping[str, JsonValue] | None = None,
        transaction: Transaction | None = None,
    ) -> None:
        values = self._project_values(project, plan=plan or {})
        with self._write(transaction) as tx:
            tx.execute(
                """
                INSERT INTO projects(
                    id, objective, repo_root, profile, initial_sha, integration_ref,
                    integration_tip, plan_json, plan_version, architecture_hash,
                    policy_json, supervisor_policy_json, status, version, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                values,
            )

    def get_project(self, project_id: UUID) -> Project | None:
        row = self.database.fetch_one("SELECT * FROM projects WHERE id=?", (str(project_id),))
        return self._project_from_row(row) if row is not None else None

    def save_project(
        self,
        project: Project,
        *,
        expected_version: int,
        plan: Mapping[str, JsonValue] | None = None,
        transaction: Transaction | None = None,
    ) -> None:
        if project.version != expected_version + 1:
            raise ValueError("replacement project version must equal expected_version + 1")
        document = project.model_dump(mode="json")
        with self._write(transaction) as tx:
            current = tx.execute(
                "SELECT * FROM projects WHERE id=? AND version=?",
                (str(project.id), expected_version),
            ).fetchone()
            if current is None:
                raise ConcurrentUpdateError(
                    f"project {project.id} no longer has expected version {expected_version}"
                )
            immutable = (
                project.repository_path,
                project.profile.value,
                project.initial_sha,
                document["created_at"],
            )
            stored_immutable = (
                current["repo_root"],
                current["profile"],
                current["initial_sha"],
                current["created_at"],
            )
            if immutable != stored_immutable:
                raise ValueError("project repository, profile, initial SHA, and creation time are immutable")
            if plan is None:
                if (
                    project.plan_version != current["plan_version"]
                    or project.architecture_hash != current["architecture_hash"]
                ):
                    raise ValueError("plan metadata requires an atomic plan document update")
                plan_json = current["plan_json"]
            else:
                if project.plan_version != int(current["plan_version"]) + 1:
                    raise ValueError("replacement plan version must increment by one")
                plan_json = _json(plan)
            cursor = tx.execute(
                """
                UPDATE projects SET objective=?, integration_ref=?, integration_tip=?, plan_json=?, plan_version=?,
                    architecture_hash=?, policy_json=?, supervisor_policy_json=?, status=?,
                    version=?, updated_at=?
                WHERE id=? AND version=?
                """,
                (
                    project.objective, project.integration_ref, project.integration_tip,
                    plan_json, project.plan_version, project.architecture_hash,
                    _json(project.policy_snapshot), _json(project.supervisor_policy),
                    project.status.value, project.version, document["updated_at"],
                    str(project.id), expected_version,
                ),
            )
            if cursor.rowcount != 1:
                raise ConcurrentUpdateError(
                    f"project {project.id} no longer has expected version {expected_version}"
                )

    def get_project_plan(self, project_id: UUID) -> dict[str, JsonValue]:
        row = self.database.fetch_one("SELECT plan_json FROM projects WHERE id=?", (str(project_id),))
        if row is None:
            raise PersistenceError(f"project {project_id} does not exist")
        return json.loads(row["plan_json"])

    @staticmethod
    def _project_values(
        project: Project, *, plan: Mapping[str, JsonValue]
    ) -> tuple[object, ...]:
        document = project.model_dump(mode="json")
        return (
            str(project.id),
            project.objective,
            project.repository_path,
            project.profile.value,
            project.initial_sha,
            project.integration_ref,
            project.integration_tip,
            _json(plan),
            project.plan_version,
            project.architecture_hash,
            _json(project.policy_snapshot),
            _json(project.supervisor_policy),
            project.status.value,
            project.version,
            document["created_at"],
            document["updated_at"],
        )

    @staticmethod
    def _project_from_row(row: Any) -> Project:
        return _model_json(
            Project,
            {
                "schema_version": 1,
                "id": row["id"],
                "objective": row["objective"],
                "repository_path": row["repo_root"],
                "profile": row["profile"],
                "initial_sha": row["initial_sha"],
                "integration_ref": row["integration_ref"],
                "integration_tip": row["integration_tip"],
                "plan_version": row["plan_version"],
                "architecture_hash": row["architecture_hash"],
                "policy_snapshot": json.loads(row["policy_json"]),
                "supervisor_policy": json.loads(row["supervisor_policy_json"]),
                "status": row["status"],
                "version": row["version"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            },
        )  # type: ignore[return-value]

    def create_task(
        self,
        task: Task,
        dependencies: Iterable[TaskDependency] = (),
        *,
        transaction: Transaction | None = None,
    ) -> None:
        dependencies = tuple(dependencies)
        dependency_ids = tuple(item.prerequisite_task_id for item in dependencies)
        if dependency_ids != task.dependency_ids:
            raise ValueError("dependency rows must match task.dependency_ids in order")
        for dependency in dependencies:
            if dependency.project_id != task.project_id or dependency.task_id != task.id:
                raise ValueError("dependency row does not belong to the task and project")
        with self._write(transaction) as tx:
            self._insert_task(tx, task)
            tx.executemany(
                """
                INSERT INTO task_dependencies(
                    project_id, task_id, prerequisite_id, dependency_type, position
                ) VALUES (?, ?, ?, ?, ?)
                """,
                [
                    (
                        str(item.project_id),
                        str(item.task_id),
                        str(item.prerequisite_task_id),
                        item.dependency_type.value,
                        position,
                    )
                    for position, item in enumerate(dependencies)
                ],
            )

    def _insert_task(self, tx: Transaction, task: Task) -> None:
        values = self._task_values(task)
        tx.execute(
            """
            INSERT INTO tasks(
                id, project_id, parent_id, kind, description, priority, contract_json,
                acceptance_json, relevant_paths_json, relevant_symbols_json,
                write_scope_json, validation_policy_json, next_action, base_sha,
                candidate_sha, integrated_sha, active_attempt_id, status, version,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (*values, _utc_now_text(), _utc_now_text()),
        )

    def get_task(self, task_id: UUID) -> Task | None:
        with self.database.read_transaction() as connection:
            row = connection.execute("SELECT * FROM tasks WHERE id=?", (str(task_id),)).fetchone()
            if row is None:
                return None
            dependencies = connection.execute(
                "SELECT prerequisite_id FROM task_dependencies WHERE task_id=? ORDER BY position",
                (str(task_id),),
            ).fetchall()
        return self._task_from_row(row, tuple(item["prerequisite_id"] for item in dependencies))

    def get_task_dependencies(
        self,
        task_id: UUID,
        *,
        transaction: Transaction | None = None,
    ) -> tuple[TaskDependency, ...]:
        """Return the task's typed dependency rows in their persisted order."""

        statement = """
            SELECT project_id, task_id, prerequisite_id, dependency_type
            FROM task_dependencies
            WHERE task_id=?
            ORDER BY position
        """
        if transaction is not None:
            self.database.require_transaction(transaction)
            rows = transaction.execute(statement, (str(task_id),)).fetchall()
        else:
            rows = self.database.fetch_all(statement, (str(task_id),))
        return tuple(
            _model_json(
                TaskDependency,
                {
                    "schema_version": 1,
                    "project_id": row["project_id"],
                    "task_id": row["task_id"],
                    "prerequisite_task_id": row["prerequisite_id"],
                    "dependency_type": row["dependency_type"],
                },
            )
            for row in rows
        )  # type: ignore[return-value]

    def save_task(
        self,
        task: Task,
        dependencies: Iterable[TaskDependency],
        *,
        expected_version: int,
        transaction: Transaction | None = None,
    ) -> None:
        if task.version != expected_version + 1:
            raise ValueError("replacement task version must equal expected_version + 1")
        dependencies = tuple(dependencies)
        if tuple(item.prerequisite_task_id for item in dependencies) != task.dependency_ids:
            raise ValueError("dependency rows must match task.dependency_ids in order")
        for dependency in dependencies:
            if dependency.project_id != task.project_id or dependency.task_id != task.id:
                raise ValueError("dependency row does not belong to the task and project")
        values = self._task_values(task)
        with self._write(transaction) as tx:
            current = tx.execute(
                "SELECT * FROM tasks WHERE id=? AND version=?",
                (str(task.id), expected_version),
            ).fetchone()
            if current is None:
                raise ConcurrentUpdateError(
                    f"task {task.id} no longer has expected version {expected_version}"
                )
            immutable = (values[1], values[2], values[3])
            stored_immutable = (
                current["project_id"], current["parent_id"], current["kind"],
            )
            if immutable != stored_immutable:
                raise ValueError("task project, parent, and kind are immutable")
            cursor = tx.execute(
                """
                UPDATE tasks SET description=?, priority=?, contract_json=?, acceptance_json=?, relevant_paths_json=?,
                    relevant_symbols_json=?, write_scope_json=?, validation_policy_json=?,
                    next_action=?, base_sha=?, candidate_sha=?, integrated_sha=?,
                    active_attempt_id=?, status=?, version=?, updated_at=?
                WHERE id=? AND version=?
                """,
                (*values[4:], _utc_now_text(), values[0], expected_version),
            )
            if cursor.rowcount != 1:
                raise ConcurrentUpdateError(
                    f"task {task.id} no longer has expected version {expected_version}"
                )
            tx.execute("DELETE FROM task_dependencies WHERE task_id=?", (str(task.id),))
            tx.executemany(
                """
                INSERT INTO task_dependencies(
                    project_id, task_id, prerequisite_id, dependency_type, position
                ) VALUES (?, ?, ?, ?, ?)
                """,
                [
                    (
                        str(item.project_id), str(item.task_id), str(item.prerequisite_task_id),
                        item.dependency_type.value, position,
                    )
                    for position, item in enumerate(dependencies)
                ],
            )

    @staticmethod
    def _task_values(task: Task) -> tuple[object, ...]:
        return (
            str(task.id),
            str(task.project_id),
            str(task.parent_id) if task.parent_id else None,
            task.kind.value,
            task.description,
            task.priority,
            _json(task.contract),
            _json(task.acceptance_criteria),
            _json(task.relevant_paths),
            _json(task.relevant_symbols),
            _json(task.write_scope),
            _json(task.validation_policy),
            task.next_action,
            task.base_sha,
            task.candidate_sha,
            task.integrated_sha,
            str(task.active_attempt_id) if task.active_attempt_id else None,
            task.status.value,
            task.version,
        )

    @staticmethod
    def _task_from_row(row: Any, dependency_ids: tuple[str, ...]) -> Task:
        return _model_json(
            Task,
            {
                "schema_version": 1,
                "id": row["id"],
                "project_id": row["project_id"],
                "parent_id": row["parent_id"],
                "kind": row["kind"],
                "description": row["description"],
                "priority": row["priority"],
                "contract": json.loads(row["contract_json"]),
                "acceptance_criteria": json.loads(row["acceptance_json"]),
                "relevant_paths": json.loads(row["relevant_paths_json"]),
                "relevant_symbols": json.loads(row["relevant_symbols_json"]),
                "write_scope": json.loads(row["write_scope_json"]),
                "validation_policy": json.loads(row["validation_policy_json"]),
                "dependency_ids": dependency_ids,
                "next_action": row["next_action"],
                "base_sha": row["base_sha"],
                "candidate_sha": row["candidate_sha"],
                "integrated_sha": row["integrated_sha"],
                "active_attempt_id": row["active_attempt_id"],
                "status": row["status"],
                "version": row["version"],
            },
        )  # type: ignore[return-value]

    def create_attempt(
        self, attempt: Attempt, *, transaction: Transaction | None = None
    ) -> None:
        with self._write(transaction) as tx:
            tx.execute(
                """
                INSERT INTO attempts(
                    id, task_id, ordinal, kind, previous_attempt_id, base_sha,
                    input_manifest_hash, workspace_path, session_id, status,
                    failure_class, failure_fingerprint, checkpoint_ref, candidate_ref,
                    version, created_at, started_at, finished_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                self._attempt_values(attempt),
            )

    def get_attempt(self, attempt_id: UUID) -> Attempt | None:
        row = self.database.fetch_one("SELECT * FROM attempts WHERE id=?", (str(attempt_id),))
        return self._attempt_from_row(row) if row is not None else None

    def save_attempt(
        self,
        attempt: Attempt,
        *,
        expected_version: int,
        expected_session_id: UUID,
        transaction: Transaction | None = None,
    ) -> None:
        if attempt.version != expected_version + 1:
            raise ValueError("replacement attempt version must equal expected_version + 1")
        values = self._attempt_values(attempt)
        with self._write(transaction) as tx:
            current = tx.execute(
                "SELECT * FROM attempts WHERE id=? AND version=?",
                (str(attempt.id), expected_version),
            ).fetchone()
            if current is None:
                raise ConcurrentUpdateError(
                    f"attempt {attempt.id} failed version or session fencing"
                )
            immutable = (*values[1:9], values[15])
            stored_immutable = (
                current["task_id"], current["ordinal"], current["kind"],
                current["previous_attempt_id"], current["base_sha"],
                current["input_manifest_hash"], current["workspace_path"],
                current["session_id"], current["created_at"],
            )
            if immutable != stored_immutable:
                raise ValueError("attempt provenance and session identity are immutable")
            cursor = tx.execute(
                """
                UPDATE attempts SET status=?, failure_class=?, failure_fingerprint=?,
                    checkpoint_ref=?, candidate_ref=?, version=?, started_at=?, finished_at=?
                WHERE id=? AND version=? AND session_id=?
                """,
                (
                    *values[9:15], values[16], values[17], values[0],
                    expected_version, str(expected_session_id),
                ),
            )
            if cursor.rowcount != 1:
                raise ConcurrentUpdateError(
                    f"attempt {attempt.id} failed version or session fencing"
                )

    @staticmethod
    def _attempt_values(attempt: Attempt) -> tuple[object, ...]:
        document = attempt.model_dump(mode="json")
        return (
            str(attempt.id), str(attempt.task_id), attempt.ordinal, attempt.kind.value,
            str(attempt.previous_attempt_id) if attempt.previous_attempt_id else None,
            attempt.base_sha, attempt.input_manifest_hash, attempt.workspace_path,
            str(attempt.session_id), attempt.status.value,
            attempt.failure_class.value if attempt.failure_class else None,
            attempt.failure_fingerprint, attempt.checkpoint_ref, attempt.candidate_ref,
            attempt.version, document["created_at"], document["started_at"], document["finished_at"],
        )

    @staticmethod
    def _attempt_from_row(row: Any) -> Attempt:
        return _model_json(
            Attempt,
            {
                "schema_version": 1,
                "id": row["id"], "task_id": row["task_id"], "ordinal": row["ordinal"],
                "kind": row["kind"], "previous_attempt_id": row["previous_attempt_id"],
                "base_sha": row["base_sha"], "input_manifest_hash": row["input_manifest_hash"],
                "workspace_path": row["workspace_path"], "session_id": row["session_id"],
                "status": row["status"], "failure_class": row["failure_class"],
                "failure_fingerprint": row["failure_fingerprint"],
                "checkpoint_ref": row["checkpoint_ref"], "candidate_ref": row["candidate_ref"],
                "version": row["version"], "created_at": row["created_at"],
                "started_at": row["started_at"], "finished_at": row["finished_at"],
            },
        )  # type: ignore[return-value]

    def reserve_budget(
        self,
        request: BudgetRequest,
        caps: BudgetCaps,
        *,
        transaction: Transaction | None = None,
    ) -> BudgetReservation:
        """Atomically reserve one call and its worst-case cost under hard caps."""

        with self._write(transaction) as tx:
            existing = tx.execute(
                "SELECT * FROM budget_reservations WHERE request_key=?", (request.request_key,)
            ).fetchone()
            if existing is not None:
                reservation = self._reservation_from_row(existing)
                expected = (
                    request.reservation_id,
                    request.project_id,
                    request.task_id,
                    request.reserved_input_tokens,
                    request.reserved_output_tokens,
                    request.reserved_cost_microusd,
                )
                actual = (
                    reservation.id,
                    reservation.project_id,
                    reservation.task_id,
                    reservation.reserved_input_tokens,
                    reservation.reserved_output_tokens,
                    reservation.reserved_cost_microusd,
                )
                if actual != expected:
                    raise PersistenceError("request_key is already bound to different reservation data")
                return reservation
            if request.reserved_input_tokens > caps.max_input_tokens_per_call:
                raise BudgetExceededError("input token cap exceeded for call")
            if request.reserved_output_tokens > caps.max_output_tokens_per_call:
                raise BudgetExceededError("output token cap exceeded for call")
            now = self._now()
            day_utc = now.date()
            project = tx.execute(
                """
                SELECT COUNT(*) AS calls,
                    COALESCE(SUM(CASE WHEN state='settled'
                        THEN COALESCE(actual_cost_microusd, reserved_cost_microusd)
                        ELSE reserved_cost_microusd END), 0) AS cost
                FROM budget_reservations
                WHERE project_id=? AND state IN ('reserved','settled','unknown')
                """,
                (str(request.project_id),),
            ).fetchone()
            global_day = tx.execute(
                """
                SELECT COALESCE(SUM(CASE WHEN state='settled'
                    THEN COALESCE(actual_cost_microusd, reserved_cost_microusd)
                    ELSE reserved_cost_microusd END), 0) AS cost
                FROM budget_reservations
                WHERE day_utc=? AND state IN ('reserved','settled','unknown')
                """,
                (day_utc.isoformat(),),
            ).fetchone()
            if int(project["calls"]) + 1 > caps.max_calls_per_project:
                raise BudgetExceededError("project call cap exhausted")
            if int(project["cost"]) + request.reserved_cost_microusd > caps.max_project_cost_microusd:
                raise BudgetExceededError("project cost cap exhausted")
            if int(global_day["cost"]) + request.reserved_cost_microusd > caps.max_global_cost_microusd_per_day:
                raise BudgetExceededError("global daily cost cap exhausted")
            created = now.isoformat().replace("+00:00", "Z")
            tx.execute(
                """
                INSERT INTO budget_reservations(
                    id, project_id, task_id, request_key, reserved_input_tokens,
                    reserved_output_tokens, reserved_cost_microusd, actual_cost_microusd,
                    state, day_utc, version, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL, 'reserved', ?, 0, ?, ?)
                """,
                (
                    str(request.reservation_id), str(request.project_id),
                    str(request.task_id) if request.task_id else None, request.request_key,
                    request.reserved_input_tokens, request.reserved_output_tokens,
                    request.reserved_cost_microusd, day_utc.isoformat(), created, created,
                ),
            )
            row = tx.execute(
                "SELECT * FROM budget_reservations WHERE id=?", (str(request.reservation_id),)
            ).fetchone()
            return self._reservation_from_row(row)

    def get_budget_reservation(self, reservation_id: UUID) -> BudgetReservation | None:
        row = self.database.fetch_one(
            "SELECT * FROM budget_reservations WHERE id=?", (str(reservation_id),)
        )
        return self._reservation_from_row(row) if row is not None else None

    @staticmethod
    def _reservation_from_row(row: Any) -> BudgetReservation:
        return _model_json(
            BudgetReservation,
            {
                "schema_version": 1, "id": row["id"], "project_id": row["project_id"],
                "task_id": row["task_id"], "request_key": row["request_key"],
                "reserved_input_tokens": row["reserved_input_tokens"],
                "reserved_output_tokens": row["reserved_output_tokens"],
                "reserved_cost_microusd": row["reserved_cost_microusd"],
                "actual_cost_microusd": row["actual_cost_microusd"], "state": row["state"],
                "day_utc": row["day_utc"], "version": row["version"],
                "created_at": row["created_at"], "updated_at": row["updated_at"],
            },
        )  # type: ignore[return-value]

    def create_model_call(
        self, call: ModelCallRecord, *, transaction: Transaction | None = None
    ) -> None:
        document = call.model_dump(mode="json")
        with self._write(transaction) as tx:
            if call.reservation_id is not None:
                reservation = tx.execute(
                    "SELECT * FROM budget_reservations WHERE id=?",
                    (str(call.reservation_id),),
                ).fetchone()
                if reservation is None:
                    raise PersistenceError("model call reservation does not exist")
                expected = (
                    str(call.project_id),
                    str(call.task_id) if call.task_id else None,
                    call.request_key,
                    call.reserved_input_tokens,
                    call.reserved_output_tokens,
                    call.reserved_cost_microusd,
                )
                actual = (
                    reservation["project_id"],
                    reservation["task_id"],
                    reservation["request_key"],
                    reservation["reserved_input_tokens"],
                    reservation["reserved_output_tokens"],
                    reservation["reserved_cost_microusd"],
                )
                if actual != expected:
                    raise PersistenceError("model call does not match its budget reservation")
            tx.execute(
                """
                INSERT INTO model_calls(
                    id, project_id, task_id, attempt_id, reservation_id, role, provider,
                    model, request_key, provider_response_id, reserved_input_tokens,
                    reserved_output_tokens, reserved_cost_microusd, usage_json,
                    price_snapshot_json, billing_state, version, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(call.id), str(call.project_id), str(call.task_id) if call.task_id else None,
                    str(call.attempt_id) if call.attempt_id else None,
                    str(call.reservation_id) if call.reservation_id else None, call.role,
                    call.provider, call.model, call.request_key, call.provider_response_id,
                    call.reserved_input_tokens, call.reserved_output_tokens,
                    call.reserved_cost_microusd, _json(call.usage) if call.usage is not None else None,
                    _json(call.price_snapshot), call.billing_state.value, call.version,
                    document["created_at"], document["updated_at"],
                ),
            )

    def get_model_call(self, call_id: UUID) -> ModelCallRecord | None:
        row = self.database.fetch_one("SELECT * FROM model_calls WHERE id=?", (str(call_id),))
        if row is None:
            return None
        return _model_json(
            ModelCallRecord,
            {
                "schema_version": 1, "id": row["id"], "project_id": row["project_id"],
                "task_id": row["task_id"], "attempt_id": row["attempt_id"],
                "reservation_id": row["reservation_id"], "role": row["role"],
                "provider": row["provider"], "model": row["model"],
                "request_key": row["request_key"],
                "provider_response_id": row["provider_response_id"],
                "reserved_input_tokens": row["reserved_input_tokens"],
                "reserved_output_tokens": row["reserved_output_tokens"],
                "reserved_cost_microusd": row["reserved_cost_microusd"],
                "usage": json.loads(row["usage_json"]) if row["usage_json"] else None,
                "price_snapshot": json.loads(row["price_snapshot_json"]),
                "billing_state": row["billing_state"], "version": row["version"],
                "created_at": row["created_at"], "updated_at": row["updated_at"],
            },
        )  # type: ignore[return-value]

    def get_model_call_by_request_key(self, request_key: str) -> ModelCallRecord | None:
        row = self.database.fetch_one("SELECT id FROM model_calls WHERE request_key=?", (request_key,))
        return self.get_model_call(UUID(row["id"])) if row is not None else None

    def update_model_call_billing(
        self,
        call_id: UUID,
        update: BillingUpdate,
        *,
        expected_version: int,
        transaction: Transaction | None = None,
    ) -> ModelCallRecord:
        """Atomically finalize both the model ledger and its reservation."""

        allowed = {
            BillingState.SETTLED: BudgetReservationState.SETTLED,
            BillingState.RELEASED: BudgetReservationState.RELEASED,
            BillingState.UNKNOWN: BudgetReservationState.UNKNOWN,
        }
        if update.state not in allowed:
            raise PersistenceError("billing update must leave the reserved state")
        if update.state is BillingState.SETTLED and (
            update.usage is None or update.actual_cost_microusd is None
            or update.provider_response_id is None
        ):
            raise PersistenceError("settlement requires response ID, usage and actual cost")
        if update.state is not BillingState.SETTLED and update.actual_cost_microusd is not None:
            raise PersistenceError("only settlement may record actual cost")
        if update.state is BillingState.RELEASED and update.usage is not None:
            raise PersistenceError("released calls cannot record usage")
        with self._write(transaction) as tx:
            row = tx.execute("SELECT * FROM model_calls WHERE id=?", (str(call_id),)).fetchone()
            if row is None:
                raise PersistenceError("model call does not exist")
            if row["version"] != expected_version:
                raise ConcurrentUpdateError("model call version changed")
            if row["billing_state"] != BillingState.RESERVED.value:
                raise PersistenceError("model call billing state is already final")
            if row["reservation_id"] is None:
                raise PersistenceError("reserved model call lacks a reservation")
            reservation = tx.execute(
                "SELECT * FROM budget_reservations WHERE id=?", (row["reservation_id"],)
            ).fetchone()
            if reservation is None or reservation["state"] != BudgetReservationState.RESERVED.value:
                raise PersistenceError("budget reservation is missing or already final")
            now = self._now().isoformat().replace("+00:00", "Z")
            usage_json = _json(update.usage) if update.usage is not None else None
            cursor = tx.execute(
                """
                UPDATE model_calls SET provider_response_id=?, usage_json=?, billing_state=?,
                    version=version+1, updated_at=?
                WHERE id=? AND version=? AND billing_state='reserved'
                """,
                (
                    update.provider_response_id, usage_json, update.state.value, now,
                    str(call_id), expected_version,
                ),
            )
            if cursor.rowcount != 1:
                raise ConcurrentUpdateError("model call billing update lost its race")
            cursor = tx.execute(
                """
                UPDATE budget_reservations SET actual_cost_microusd=?, state=?,
                    version=version+1, updated_at=?
                WHERE id=? AND version=? AND state='reserved'
                """,
                (
                    update.actual_cost_microusd, allowed[update.state].value, now,
                    row["reservation_id"], reservation["version"],
                ),
            )
            if cursor.rowcount != 1:
                raise ConcurrentUpdateError("budget settlement lost its race")
        result = self.get_model_call(call_id)
        if result is None:  # pragma: no cover - protected by the transaction above
            raise PersistenceError("updated model call disappeared")
        return result
