"""Bounded, immutable recovery evidence written only by the conductor."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Literal, TypeVar
from uuid import UUID, uuid4

from pydantic import UUID4, model_validator

from localforge.domain._base import SchemaModel, Sha256, UtcDateTime
from localforge.errors import PersistenceError
from localforge.security import inspect_directory, read_verified_regular_file

RecordModel = TypeVar("RecordModel", bound=SchemaModel)
MAX_RECORD_BYTES = 8 * 1024 * 1024


def _canonical(document: object) -> bytes:
    return json.dumps(
        document, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def record_path(state_root: Path, kind: str, attempt_id: UUID) -> Path:
    if kind not in {"frozen", "exchange", "candidate", "repair_input"}:
        raise ValueError("unknown recovery record kind")
    return state_root / "recovery-records" / kind / f"{attempt_id.hex}.json"


def _encoded_record(kind: str, value: SchemaModel) -> bytes:
    document = value.model_dump(mode="json")
    digest = hashlib.sha256(_canonical(document)).hexdigest()
    encoded = _canonical({"kind": kind, "document": document, "sha256": digest})
    if len(encoded) > MAX_RECORD_BYTES:
        raise PersistenceError("recovery record exceeds its byte limit")
    return encoded


def _prepare_parent(path: Path, state_root: Path) -> None:
    root = state_root.absolute()
    if root not in path.absolute().parents:
        raise PersistenceError("recovery record is outside the state root")
    inspect_directory(root)
    current = root
    for component in path.relative_to(root).parts[:-1]:
        current = current / component
        current.mkdir(exist_ok=True)
        inspect_directory(current, trusted_root=root)


def write_record(path: Path, kind: str, value: SchemaModel, *, state_root: Path) -> None:
    """Publish complete evidence atomically; a repeated write must be identical."""

    _prepare_parent(path, state_root)
    encoded = _encoded_record(kind, value)
    if path.exists():
        existing, _, _ = read_verified_regular_file(
            path, trusted_root=state_root, max_bytes=MAX_RECORD_BYTES,
        )
        if existing != encoded:
            raise PersistenceError("immutable recovery evidence changed")
        return
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        # Only this conductor owns the state root; preserve immutability even
        # if a competing filesystem writer unexpectedly creates the target.
        if path.exists():
            raise PersistenceError("recovery evidence appeared during publication")
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def read_record(
    path: Path, kind: str, model_type: type[RecordModel], *, state_root: Path,
    expected_sha256: str | None = None,
) -> RecordModel:
    data, _, _ = read_verified_regular_file(
        path, trusted_root=state_root, max_bytes=MAX_RECORD_BYTES, expected_sha256=expected_sha256,
    )
    document = json.loads(data)
    if data != _canonical(document):
        raise PersistenceError("recovery evidence is not canonical JSON")
    if not isinstance(document, dict) or set(document) != {"kind", "document", "sha256"}:
        raise PersistenceError("invalid recovery evidence envelope")
    if document["kind"] != kind or not isinstance(document["document"], dict):
        raise PersistenceError("recovery evidence kind does not match")
    digest = hashlib.sha256(_canonical(document["document"])).hexdigest()
    if digest != document["sha256"]:
        raise PersistenceError("recovery evidence checksum does not match")
    # JSON validation preserves strict UUID/datetime parsing without permitting
    # coercion from arbitrary Python objects.
    return model_type.model_validate_json(_canonical(document["document"]))


class SandboxOwnershipRecord(SchemaModel):
    run_id: UUID4
    session_id: UUID4
    attempt_id: UUID4
    request_hash: Sha256
    absent_before_start: Literal[True] = True
    state: Literal["start_reserved", "stopped"]
    created_at: UtcDateTime
    stopped_at: UtcDateTime | None = None

    @model_validator(mode="after")
    def stop_is_bound(self) -> "SandboxOwnershipRecord":
        if (self.state == "stopped") != (self.stopped_at is not None):
            raise ValueError("Sandbox ownership stop state is inconsistent")
        if self.stopped_at is not None and self.stopped_at < self.created_at:
            raise ValueError("Sandbox ownership stop precedes its reservation")
        return self


def write_sandbox_ownership(
    run_root: Path, record: SandboxOwnershipRecord, *, replace_started: bool = False,
) -> None:
    """Only a matching reserved record may advance to the stopped state."""

    path = run_root / "ownership.json"
    state_root = run_root.parent.parent
    if not replace_started:
        write_record(path, "sandbox_ownership", record, state_root=state_root)
        return
    previous = read_record(path, "sandbox_ownership", SandboxOwnershipRecord, state_root=state_root)
    if previous.state == "stopped":
        if previous != record:
            raise PersistenceError("stopped Sandbox ownership evidence changed")
        return
    immutable = {"state", "stopped_at"}
    if previous.model_dump(exclude=immutable) != record.model_dump(exclude=immutable):
        raise PersistenceError("Sandbox ownership provenance changed")
    if record.state != "stopped":
        raise PersistenceError("Sandbox ownership may only advance to stopped")
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(_encoded_record("sandbox_ownership", record))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()
