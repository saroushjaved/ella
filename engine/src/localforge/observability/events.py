"""Monotonic event allocation and readback."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from pydantic import Field, JsonValue, UUID4, field_validator

from localforge.domain._base import MAX_STRUCTURED_BYTES, SchemaModel, ShortText, UtcDateTime, structured_size
from localforge.domain.events import Event
from localforge.persistence.sqlite import SQLiteStore, Transaction


class EventDraft(SchemaModel):
    event_id: UUID4
    project_id: UUID4
    task_id: UUID4 | None = None
    attempt_id: UUID4 | None = None
    entity_type: ShortText
    entity_id: UUID4
    event_type: ShortText
    entity_version: int = Field(ge=0)
    occurred_at: UtcDateTime
    monotonic_duration_ms: int | None = Field(default=None, ge=0, le=604_800_000)
    payload: dict[str, JsonValue]
    redacted: bool = False

    @field_validator("payload")
    @classmethod
    def payload_is_bounded(cls, value: dict[str, JsonValue]) -> dict[str, JsonValue]:
        if structured_size(value) > MAX_STRUCTURED_BYTES:
            raise ValueError("event payload exceeds 64 KiB")
        return value


class EventAppender:
    def __init__(self, database: SQLiteStore) -> None:
        self.database = database

    def append(self, draft: EventDraft, *, transaction: Transaction | None = None) -> Event:
        if transaction is not None:
            self.database.require_transaction(transaction)
            return self._append(transaction, draft)
        with self.database.transaction() as tx:
            return self._append(tx, draft)

    @staticmethod
    def _append(transaction: Transaction, draft: EventDraft) -> Event:
        document = draft.model_dump(mode="json")
        cursor = transaction.execute(
            """
            INSERT INTO events(
                event_id, project_id, task_id, attempt_id, entity_type, entity_id,
                event_type, entity_version, occurred_at, monotonic_duration_ms,
                payload_json, redacted
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(draft.event_id), str(draft.project_id),
                str(draft.task_id) if draft.task_id else None,
                str(draft.attempt_id) if draft.attempt_id else None,
                draft.entity_type, str(draft.entity_id), draft.event_type,
                draft.entity_version, document["occurred_at"],
                draft.monotonic_duration_ms,
                json.dumps(
                    draft.payload, sort_keys=True, separators=(",", ":"),
                    ensure_ascii=False, allow_nan=False,
                ),
                int(draft.redacted),
            ),
        )
        return Event(sequence=int(cursor.lastrowid), **draft.model_dump(exclude={"schema_version"}))

    def list_project(self, project_id: UUID, *, after_sequence: int = 0, limit: int = 100) -> tuple[Event, ...]:
        if after_sequence < 0:
            raise ValueError("after_sequence must be nonnegative")
        if not 1 <= limit <= 10_000:
            raise ValueError("limit must be between 1 and 10000")
        rows = self.database.fetch_all(
            """
            SELECT * FROM events
            WHERE project_id=? AND sequence>?
            ORDER BY sequence LIMIT ?
            """,
            (str(project_id), after_sequence, limit),
        )
        return tuple(self._from_row(row) for row in rows)

    @staticmethod
    def _from_row(row: Any) -> Event:
        document = {
            "schema_version": 1,
            "sequence": row["sequence"], "event_id": row["event_id"],
            "project_id": row["project_id"], "task_id": row["task_id"],
            "attempt_id": row["attempt_id"], "entity_type": row["entity_type"],
            "entity_id": row["entity_id"], "event_type": row["event_type"],
            "entity_version": row["entity_version"], "occurred_at": row["occurred_at"],
            "monotonic_duration_ms": row["monotonic_duration_ms"],
            "payload": json.loads(row["payload_json"]), "redacted": bool(row["redacted"]),
        }
        return Event.model_validate_json(json.dumps(document, separators=(",", ":")))
