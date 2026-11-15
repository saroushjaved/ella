from __future__ import annotations

import asyncio
import base64
import hashlib
import json
from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest
from pydantic import ValidationError

from localforge.errors import SandboxCancelledError, SandboxProtocolError, SandboxTimeoutError
from localforge.models import CancellationToken
from localforge.profiles import build_python_profile
from localforge.repository.exchange import SnapshotEntry
from localforge.sandbox import (
    SandboxCommandResult,
    SandboxCommandStatus,
    ScriptedSandbox,
    ScriptedSandboxResult,
    await_sandbox_operation,
    build_sandbox_request,
    build_sandbox_result,
    parse_mailbox_json,
    validate_sandbox_result,
)


START = datetime(2026, 9, 22, tzinfo=timezone.utc)
RUN = UUID("10000000-0000-4000-8000-000000000001")
OPERATION = UUID("20000000-0000-4000-8000-000000000002")
SESSION = UUID("30000000-0000-4000-8000-000000000003")
ATTEMPT = UUID("40000000-0000-4000-8000-000000000004")


def _entry(path: str, content: bytes) -> SnapshotEntry:
    return SnapshotEntry(
        path=path,
        sha256=hashlib.sha256(content).hexdigest(),
        byte_length=len(content),
    )


def _request():
    return build_sandbox_request(
        run_id=RUN,
        operation_id=OPERATION,
        session_id=SESSION,
        attempt_id=ATTEMPT,
        nonce="a" * 64,
        source_revision="1" * 40,
        tree_sha="2" * 40,
        source_manifest_hash="b" * 64,
        policy=build_python_profile(),
        environment_entries=(_entry("python/python.exe", b"trusted-runtime"),),
        runner_sha256="c" * 64,
        created_at=START,
        expires_at=START + timedelta(minutes=2),
        source_entries=(_entry("src/app.py", b"print(1)\n"),),
        command_ids=("pytest",),
    )


def _result(request, *, stdout: bytes = b"ok\n"):
    command = SandboxCommandResult(
        command_id="pytest",
        status=SandboxCommandStatus.PASS,
        exit_code=0,
        duration_ms=10,
        stdout_base64=base64.b64encode(stdout).decode("ascii"),
        stderr_base64="",
        stdout_sha256=hashlib.sha256(stdout).hexdigest(),
        stderr_sha256=hashlib.sha256(b"").hexdigest(),
        stdout_truncated=False,
        stderr_truncated=False,
    )
    return build_sandbox_result(
        run_id=request.run_id,
        operation_id=request.operation_id,
        session_id=request.session_id,
        attempt_id=request.attempt_id,
        nonce=request.nonce,
        request_hash=request.request_hash,
        source_hash=request.source_hash,
        policy_hash=request.policy_hash,
        environment_hash=request.environment_hash,
        started_at=START + timedelta(seconds=1),
        finished_at=START + timedelta(seconds=2),
        commands=(command.model_dump(mode="json"),),
        source_unchanged=True,
        process_tree_stopped=True,
        error_class=None,
    )


def test_scripted_backend_accepts_bound_result_without_executing_code() -> None:
    request = _request()
    result = _result(request)
    fake = ScriptedSandbox(
        (ScriptedSandboxResult(result),),
        clock=lambda: START + timedelta(seconds=3),
    )
    returned = asyncio.run(fake.run(request, cancel=CancellationToken()))
    assert returned == result
    assert fake.requests == [request]
    fake.assert_exhausted()


def test_wrong_nonce_request_hash_and_command_sequence_are_rejected() -> None:
    request = _request()
    result = _result(request)
    for field, replacement in (
        ("nonce", "f" * 64),
        ("request_hash", "f" * 64),
        ("source_hash", "f" * 64),
    ):
        mutated = result.model_dump(mode="json", exclude={"result_hash"})
        mutated[field] = replacement
        valid_rehash = build_sandbox_result(**mutated)
        with pytest.raises(SandboxProtocolError, match=field):
            validate_sandbox_result(
                request, valid_rehash, observed_at=START + timedelta(seconds=3)
            )

    mutated = result.model_dump(mode="json", exclude={"result_hash"})
    mutated["commands"][0]["command_id"] = "ruff"
    with pytest.raises(SandboxProtocolError, match="command sequence"):
        validate_sandbox_result(
            request,
            build_sandbox_result(**mutated),
            observed_at=START + timedelta(seconds=3),
        )


def test_malformed_duplicate_or_tampered_mailbox_fails_closed() -> None:
    request = _request()
    result = _result(request)
    document = result.model_dump(mode="json")
    raw = json.dumps(document).encode("utf-8")
    assert parse_mailbox_json(raw, type(result)) == result
    for invalid in (
        b"{} {}",
        b"[]",
        b'{"schema_version":1,"schema_version":1}',
        b"x" * (16 * 1024 * 1024 + 1),
    ):
        with pytest.raises(SandboxProtocolError):
            parse_mailbox_json(invalid, type(result))

    document["commands"][0]["stdout_sha256"] = "f" * 64
    with pytest.raises(SandboxProtocolError):
        parse_mailbox_json(json.dumps(document).encode(), type(result))


def test_result_timestamp_and_source_integrity_must_match_request() -> None:
    request = _request()
    result = _result(request)
    with pytest.raises(SandboxProtocolError, match="future"):
        validate_sandbox_result(request, result, observed_at=START)
    changed = result.model_dump(mode="json", exclude={"result_hash"})
    changed["source_unchanged"] = False
    changed["error_class"] = "SourceChanged"
    with pytest.raises(SandboxProtocolError, match="source changed"):
        validate_sandbox_result(
            request,
            build_sandbox_result(**changed),
            observed_at=START + timedelta(seconds=3),
        )

    guest_error = result.model_dump(mode="json", exclude={"result_hash"})
    guest_error["error_class"] = "RunnerFailure"
    with pytest.raises(SandboxProtocolError, match="RunnerFailure"):
        validate_sandbox_result(
            request,
            build_sandbox_result(**guest_error),
            observed_at=START + timedelta(seconds=3),
        )


def test_capture_hash_and_exit_status_reject_impossible_claims() -> None:
    empty = hashlib.sha256(b"").hexdigest()
    base = dict(
        command_id="pytest",
        status=SandboxCommandStatus.PASS,
        exit_code=0,
        duration_ms=0,
        stdout_base64="",
        stderr_base64="",
        stdout_sha256=empty,
        stderr_sha256=empty,
        stdout_truncated=False,
        stderr_truncated=False,
    )
    with pytest.raises(ValidationError, match="exit code zero"):
        SandboxCommandResult(**{**base, "exit_code": 1})
    with pytest.raises(ValidationError, match="stdout hash"):
        SandboxCommandResult(**{**base, "stdout_sha256": "f" * 64})
    with pytest.raises(ValidationError, match="must not invent"):
        SandboxCommandResult(**{**base, "status": SandboxCommandStatus.TIMEOUT})


def test_cancel_and_timeout_drain_pending_backend_awaitable() -> None:
    async def timeout_scenario():
        await await_sandbox_operation(
            asyncio.sleep(60), cancel=CancellationToken(), timeout_seconds=0.001
        )

    with pytest.raises(SandboxTimeoutError):
        asyncio.run(timeout_scenario())

    cancel = CancellationToken()

    async def cancel_scenario():
        task = asyncio.create_task(
            await_sandbox_operation(
                asyncio.sleep(60), cancel=cancel, timeout_seconds=60
            )
        )
        await asyncio.sleep(0)
        cancel.cancel("superseded")
        await task

    with pytest.raises(SandboxCancelledError, match="superseded"):
        asyncio.run(cancel_scenario())
