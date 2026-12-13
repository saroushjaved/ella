"""Versioned, hash-bound contracts for isolated Windows Sandbox execution."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
from datetime import datetime, timezone
from enum import StrEnum
from typing import Annotated, Any, Literal, Protocol
from uuid import UUID

from pydantic import Field, StringConstraints, UUID4, model_validator
from pydantic_core import to_jsonable_python

from localforge.domain._base import (
    GitObjectId,
    SchemaModel,
    Sha256,
    ShortText,
    UtcDateTime,
    ensure_unique,
)
from localforge.errors import (
    SandboxCancelledError,
    SandboxProtocolError,
    SandboxTimeoutError,
)
from localforge.models import CancellationToken
from localforge.profiles import PythonProfile, TrustedCheck
from localforge.repository.exchange import SnapshotEntry
from localforge.tools.workspace import source_tree_hash

MAX_MAILBOX_BYTES = 16 * 1024 * 1024
MAX_CAPTURE_BYTES = 32 * 1024 * 1024
Nonce = Annotated[str, StringConstraints(strict=True, pattern=r"^[0-9a-f]{64}$")]


def _canonical_bytes(value: object) -> bytes:
    return json.dumps(
        to_jsonable_python(value, round_trip=True),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def _hash_document(value: object) -> str:
    return hashlib.sha256(_canonical_bytes(value)).hexdigest()


def _reject_duplicate_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    document: dict[str, Any] = {}
    for key, value in pairs:
        if key in document:
            raise SandboxProtocolError(f"mailbox JSON repeats object key {key!r}")
        document[key] = value
    return document


def parse_mailbox_json(data: bytes, model_type: type[SchemaModel]) -> SchemaModel:
    """Parse one bounded strict JSON object, rejecting duplicate keys."""

    if not data or len(data) > MAX_MAILBOX_BYTES:
        raise SandboxProtocolError("mailbox JSON is empty or exceeds 16 MiB")
    try:
        raw = json.loads(
            data,
            object_pairs_hook=_reject_duplicate_pairs,
            parse_constant=lambda value: (_ for _ in ()).throw(
                SandboxProtocolError(f"mailbox JSON contains invalid number {value}")
            ),
        )
    except SandboxProtocolError:
        raise
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise SandboxProtocolError("mailbox is not valid UTF-8 JSON") from exc
    if not isinstance(raw, dict):
        raise SandboxProtocolError("mailbox JSON must be one object")
    try:
        return model_type.model_validate_json(_canonical_bytes(raw))
    except Exception as exc:
        raise SandboxProtocolError(
            f"mailbox does not match {model_type.__name__}"
        ) from exc


class SandboxLimits(SchemaModel):
    memory_mb: int = Field(default=2048, ge=512, le=32_768)
    cpu_rate_percent: int = Field(default=50, ge=1, le=100)
    max_processes: int = Field(default=32, ge=1, le=256)
    wall_time_seconds: int = Field(default=1800, ge=1, le=86_400)
    max_result_bytes: int = Field(default=8 * 1024 * 1024, ge=4096, le=MAX_MAILBOX_BYTES)


class SandboxRequest(SchemaModel):
    run_id: UUID4
    operation_id: UUID4
    session_id: UUID4
    attempt_id: UUID4
    nonce: Nonce
    source_revision: GitObjectId
    tree_sha: GitObjectId
    source_hash: Sha256
    source_manifest_hash: Sha256
    policy_hash: Sha256
    environment_hash: Sha256
    runner_sha256: Sha256
    created_at: UtcDateTime
    expires_at: UtcDateTime
    source_entries: tuple[SnapshotEntry, ...] = Field(max_length=100_000)
    environment_entries: tuple[SnapshotEntry, ...] = Field(min_length=1, max_length=10_000)
    checks: tuple[TrustedCheck, ...] = Field(min_length=1, max_length=256)
    limits: SandboxLimits = Field(default_factory=SandboxLimits)
    request_hash: Sha256

    @model_validator(mode="after")
    def request_is_bound(self) -> "SandboxRequest":
        if self.expires_at <= self.created_at:
            raise ValueError("Sandbox request expiry must follow creation")
        if (self.expires_at - self.created_at).total_seconds() > 86_400:
            raise ValueError("Sandbox request lifetime exceeds 24 hours")
        source_paths = tuple(entry.path for entry in self.source_entries)
        environment_paths = tuple(entry.path for entry in self.environment_entries)
        ensure_unique(source_paths, "source entry paths")
        ensure_unique(environment_paths, "environment entry paths")
        if source_paths != tuple(sorted(source_paths, key=lambda item: item.encode("utf-8"))):
            raise ValueError("source entries are not canonically ordered")
        if environment_paths != tuple(
            sorted(environment_paths, key=lambda item: item.encode("utf-8"))
        ):
            raise ValueError("environment entries are not canonically ordered")
        if source_tree_hash(self.source_entries) != self.source_hash:
            raise ValueError("source_hash does not match source entries")
        if source_tree_hash(self.environment_entries) != self.environment_hash:
            raise ValueError("environment_hash does not match environment entries")
        ensure_unique(tuple(check.command_id for check in self.checks), "check IDs")
        expected = _hash_document(
            self.model_dump(mode="json", exclude={"request_hash"}, round_trip=True)
        )
        if self.request_hash != expected:
            raise ValueError("request_hash does not match the Sandbox request")
        return self


class SandboxCommandStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    TIMEOUT = "timeout"
    INTERRUPTED = "interrupted"
    ENVIRONMENT_ERROR = "environment_error"


class SandboxCommandResult(SchemaModel):
    command_id: ShortText
    status: SandboxCommandStatus
    exit_code: int | None = Field(default=None, ge=-2_147_483_648, le=2_147_483_647)
    duration_ms: int = Field(ge=0, le=604_800_000)
    stdout_base64: str = Field(max_length=MAX_CAPTURE_BYTES * 2)
    stderr_base64: str = Field(max_length=MAX_CAPTURE_BYTES * 2)
    stdout_sha256: Sha256
    stderr_sha256: Sha256
    stdout_truncated: bool
    stderr_truncated: bool

    @model_validator(mode="after")
    def captured_output_is_bound(self) -> "SandboxCommandResult":
        try:
            stdout = base64.b64decode(self.stdout_base64, validate=True)
            stderr = base64.b64decode(self.stderr_base64, validate=True)
        except (ValueError, base64.binascii.Error) as exc:
            raise ValueError("Sandbox output is not canonical base64") from exc
        if len(stdout) > MAX_CAPTURE_BYTES or len(stderr) > MAX_CAPTURE_BYTES:
            raise ValueError("Sandbox output exceeds the protocol capture limit")
        if base64.b64encode(stdout).decode("ascii") != self.stdout_base64:
            raise ValueError("stdout base64 is not canonical")
        if base64.b64encode(stderr).decode("ascii") != self.stderr_base64:
            raise ValueError("stderr base64 is not canonical")
        if hashlib.sha256(stdout).hexdigest() != self.stdout_sha256:
            raise ValueError("stdout hash does not match captured output")
        if hashlib.sha256(stderr).hexdigest() != self.stderr_sha256:
            raise ValueError("stderr hash does not match captured output")
        completed = {SandboxCommandStatus.PASS, SandboxCommandStatus.FAIL}
        if self.status in completed and self.exit_code is None:
            raise ValueError("completed Sandbox command requires an exit code")
        if self.status is SandboxCommandStatus.PASS and self.exit_code != 0:
            raise ValueError("passing Sandbox command requires exit code zero")
        if self.status not in completed and self.exit_code is not None:
            raise ValueError("non-completed Sandbox command must not invent an exit code")
        return self


class SandboxResult(SchemaModel):
    run_id: UUID4
    operation_id: UUID4
    session_id: UUID4
    attempt_id: UUID4
    nonce: Nonce
    request_hash: Sha256
    source_hash: Sha256
    policy_hash: Sha256
    environment_hash: Sha256
    started_at: UtcDateTime
    finished_at: UtcDateTime
    commands: tuple[SandboxCommandResult, ...] = Field(max_length=256)
    source_unchanged: bool
    process_tree_stopped: bool
    error_class: ShortText | None = None
    result_hash: Sha256

    @model_validator(mode="after")
    def result_is_consistent(self) -> "SandboxResult":
        if self.finished_at < self.started_at:
            raise ValueError("Sandbox completion precedes its start")
        ensure_unique(tuple(item.command_id for item in self.commands), "result command IDs")
        if self.error_class is None and (not self.source_unchanged or not self.process_tree_stopped):
            raise ValueError("successful mailbox requires immutable source and stopped process tree")
        expected = _hash_document(
            self.model_dump(mode="json", exclude={"result_hash"}, round_trip=True)
        )
        if self.result_hash != expected:
            raise ValueError("result_hash does not match the Sandbox result")
        return self


class Sandbox(Protocol):
    async def run(
        self,
        request: SandboxRequest,
        *,
        cancel: CancellationToken,
    ) -> SandboxResult: ...


async def await_sandbox_operation(
    operation: Any,
    *,
    cancel: CancellationToken,
    timeout_seconds: float,
) -> Any:
    """Bound one backend awaitable and drain it on cancellation or timeout."""

    cancel.raise_if_cancelled()
    task = asyncio.ensure_future(operation)
    cancellation = asyncio.create_task(cancel.wait())
    try:
        done, _ = await asyncio.wait(
            {task, cancellation},
            timeout=timeout_seconds,
            return_when=asyncio.FIRST_COMPLETED,
        )
        if cancellation in done:
            task.cancel()
            await _drain(task)
            raise SandboxCancelledError(cancellation.result())
        if task in done:
            return task.result()
        task.cancel()
        await _drain(task)
        raise SandboxTimeoutError("Sandbox operation exceeded its deadline")
    except asyncio.CancelledError as exc:
        task.cancel()
        await _drain(task)
        raise SandboxCancelledError("Sandbox task was cancelled") from exc
    finally:
        cancellation.cancel()
        await _drain(cancellation)


async def _drain(task: asyncio.Future[Any]) -> None:
    try:
        await task
    except (asyncio.CancelledError, Exception):
        pass


def build_sandbox_request(
    *,
    run_id: UUID,
    operation_id: UUID,
    session_id: UUID,
    attempt_id: UUID,
    nonce: str,
    source_revision: str,
    tree_sha: str,
    source_manifest_hash: str,
    policy: PythonProfile,
    environment_entries: tuple[SnapshotEntry, ...],
    runner_sha256: str,
    created_at: datetime,
    expires_at: datetime,
    source_entries: tuple[SnapshotEntry, ...],
    command_ids: tuple[str, ...],
    limits: SandboxLimits | None = None,
) -> SandboxRequest:
    checks: list[TrustedCheck] = []
    for command_id in command_ids:
        check = policy.get_check(command_id)
        if check is None:
            raise SandboxProtocolError(f"check {command_id!r} is absent from protected policy")
        checks.append(check)
    document = {
        "schema_version": 1,
        "run_id": str(run_id),
        "operation_id": str(operation_id),
        "session_id": str(session_id),
        "attempt_id": str(attempt_id),
        "nonce": nonce,
        "source_revision": source_revision,
        "tree_sha": tree_sha,
        "source_hash": source_tree_hash(source_entries),
        "source_manifest_hash": source_manifest_hash,
        "policy_hash": policy.policy_hash,
        "environment_hash": source_tree_hash(environment_entries),
        "runner_sha256": runner_sha256,
        "created_at": created_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "expires_at": expires_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "source_entries": [entry.model_dump(mode="json") for entry in source_entries],
        "environment_entries": [entry.model_dump(mode="json") for entry in environment_entries],
        "checks": [check.model_dump(mode="json") for check in checks],
        "limits": (limits or SandboxLimits()).model_dump(mode="json"),
    }
    encoded = json.loads(_canonical_bytes(document))
    encoded["request_hash"] = _hash_document(encoded)
    return SandboxRequest.model_validate_json(_canonical_bytes(encoded))


def build_sandbox_result(**values: Any) -> SandboxResult:
    document = to_jsonable_python({"schema_version": 1, **values}, round_trip=True)
    document["result_hash"] = _hash_document(document)
    return SandboxResult.model_validate_json(_canonical_bytes(document))


def validate_sandbox_result(
    request: SandboxRequest,
    result: SandboxResult,
    *,
    observed_at: datetime,
) -> None:
    for name in (
        "run_id",
        "operation_id",
        "session_id",
        "attempt_id",
        "nonce",
        "request_hash",
        "source_hash",
        "policy_hash",
        "environment_hash",
    ):
        if getattr(request, name) != getattr(result, name):
            raise SandboxProtocolError(f"Sandbox result has mismatched {name}")
    if result.started_at < request.created_at or result.finished_at > request.expires_at:
        raise SandboxProtocolError("Sandbox result timestamps are outside the request lifetime")
    if observed_at < result.finished_at:
        raise SandboxProtocolError("Sandbox result completion is in the future")
    expected_ids = tuple(check.command_id for check in request.checks)
    actual_ids = tuple(command.command_id for command in result.commands)
    if expected_ids != actual_ids:
        raise SandboxProtocolError("Sandbox result command sequence differs from the request")
    if not result.source_unchanged:
        raise SandboxProtocolError("Sandbox guest source changed during verification")
    if not result.process_tree_stopped:
        raise SandboxProtocolError("Sandbox process tree was not stopped")
    if result.error_class is not None:
        raise SandboxProtocolError(f"Sandbox guest reported {result.error_class}")
