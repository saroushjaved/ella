from __future__ import annotations

import asyncio
import base64
import hashlib
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

import pytest

from localforge.domain.execution import VerificationStatus
from localforge.errors import SandboxProtocolError, SandboxUnavailableError
from localforge.models import CancellationToken
from localforge.profiles import build_python_profile
from localforge.repository.exchange import SnapshotEntry, build_snapshot_manifest
from localforge.sandbox import (
    SandboxCommandResult,
    SandboxCommandStatus,
    build_sandbox_result,
    prepare_sandbox_run,
    sandbox_config_xml,
)
from localforge.sandbox.staging import git_tree_sha
from localforge.sandbox.windows import (
    WindowsSandbox,
    _listed_instances,
    _require_guest_success,
)
from localforge.serialization import canonical_json_bytes
from localforge.verification import Verifier

RUN = UUID("10000000-0000-4000-8000-000000000001")
OPERATION = UUID("20000000-0000-4000-8000-000000000002")
SESSION = UUID("30000000-0000-4000-8000-000000000003")
PROJECT = UUID("40000000-0000-4000-8000-000000000004")
TASK = UUID("50000000-0000-4000-8000-000000000005")
ATTEMPT = UUID("60000000-0000-4000-8000-000000000006")


def test_windows_store_cli_inventory_shape() -> None:
    observed = {"WindowsSandboxEnvironments": [{"Id": str(RUN)}]}
    assert _listed_instances(observed) == {str(RUN)}
    with pytest.raises(SandboxProtocolError):
        _listed_instances({"WindowsSandboxEnvironments": [{"Id": 4}]})


def test_windows_guest_exit_reply_must_succeed() -> None:
    _require_guest_success({"ExitCode": 0})
    _require_guest_success({"exitCode": 0})
    with pytest.raises(SandboxProtocolError, match="guest command exited"):
        _require_guest_success({"ExitCode": 1})
    with pytest.raises(SandboxProtocolError, match="malformed"):
        _require_guest_success({"ExitCode": True})


def test_windows_adapter_stops_before_export_after_guest_failure(case) -> None:
    prepared = _prepare(case)
    adapter = WindowsSandbox(prepared=prepared)
    calls: list[str] = []
    inventory_count = 0

    def cli(*args: str, timeout_seconds: int = 60):
        nonlocal inventory_count
        calls.append(args[0])
        if args[0] == "list":
            inventory_count += 1
            return [{"id": str(prepared.request.run_id)}] if inventory_count == 2 else []
        if args[0] == "start":
            return {"id": str(prepared.request.run_id)}
        if args[0] == "exec":
            return {"ExitCode": 1}
        if args[0] == "stop":
            return None
        raise AssertionError("failed guest must not reach exporter")

    adapter._cli = cli  # type: ignore[method-assign]
    with pytest.raises(SandboxProtocolError, match="guest command exited"):
        adapter._run_blocking(prepared.request, CancellationToken())
    assert calls == ["list", "start", "list", "exec", "stop", "list"]


def _entry(path: str, data: bytes) -> SnapshotEntry:
    return SnapshotEntry(
        path=path, sha256=hashlib.sha256(data).hexdigest(), byte_length=len(data)
    )


@pytest.fixture
def case(tmp_path: Path):
    state = tmp_path / "state"
    source = tmp_path / "source"
    runtime = tmp_path / "runtime"
    state.mkdir()
    (source / "src").mkdir(parents=True)
    (runtime / "python").mkdir(parents=True)
    source_bytes = b"print('safe')\n"
    runtime_bytes = b"fake pinned runtime; never executed"
    (source / "src" / "app.py").write_bytes(source_bytes)
    (runtime / "python" / "python.exe").write_bytes(runtime_bytes)
    runner = tmp_path / "runner.exe"
    runner.write_bytes(b"fake pinned guest runner; never executed")
    snapshot = build_snapshot_manifest(
        operation_id=OPERATION,
        project_id=PROJECT,
        task_id=TASK,
        attempt_id=ATTEMPT,
        source_revision="1" * 40,
        root_path=source,
        entries=(_entry("src/app.py", source_bytes),),
        created_at=datetime.now(timezone.utc),
    )
    return state, source, runtime, runner, snapshot, (_entry("python/python.exe", runtime_bytes),)


def _prepare(case):
    state, _, runtime, runner, snapshot, environment = case
    return prepare_sandbox_run(
        state_root=state,
        snapshot=snapshot,
        policy=build_python_profile(),
        command_ids=("pytest",),
        runtime_root=runtime,
        environment_entries=environment,
        runner_path=runner,
        expected_runner_sha256=hashlib.sha256(runner.read_bytes()).hexdigest(),
        session_id=SESSION,
        run_id=RUN,
    )


def test_staging_copies_exact_frozen_bytes_and_maps_only_read_only_input(case) -> None:
    prepared = _prepare(case)
    request = prepared.request
    assert (prepared.input_root / "source" / "src" / "app.py").read_bytes() == b"print('safe')\n"
    assert (prepared.input_root / "runtime" / "python" / "python.exe").read_bytes().startswith(b"fake pinned")
    assert (prepared.input_root / "runner.exe").is_file()
    assert (prepared.input_root / "exporter.exe").read_bytes() == (prepared.input_root / "runner.exe").read_bytes()
    assert (prepared.input_root / "request.json").is_file()
    assert (prepared.input_root / "policy.json").is_file()
    assert request.tree_sha == git_tree_sha(case[1], case[4].entries, oid_hex_length=40)
    xml = sandbox_config_xml(prepared)
    assert xml.count("<MappedFolder>") == 1
    assert "<Networking>Disable</Networking>" in xml
    assert "<vGPU>Disable</vGPU>" in xml
    assert "<ClipboardRedirection>Disable</ClipboardRedirection>" in xml
    assert "<ReadOnly>true</ReadOnly>" in xml
    assert "<ReadOnly>false</ReadOnly>" not in xml
    assert "LocalForgeOutput" not in xml
    assert ".git" not in xml


def test_staging_rejects_unpinned_guest_runner(case) -> None:
    state, _, runtime, runner, snapshot, environment = case
    with pytest.raises(SandboxUnavailableError, match="pinned hash"):
        prepare_sandbox_run(
            state_root=state,
            snapshot=snapshot,
            policy=build_python_profile(),
            command_ids=("pytest",),
            runtime_root=runtime,
            environment_entries=environment,
            runner_path=runner,
            expected_runner_sha256="0" * 64,
            session_id=SESSION,
            run_id=RUN,
        )
    assert not (state / "sandbox-runs" / str(RUN)).exists()


def test_windows_adapter_stops_owned_instance_after_bad_start_reply(case) -> None:
    prepared = _prepare(case)
    adapter = WindowsSandbox(prepared=prepared)
    calls: list[tuple[str, ...]] = []

    def cli(*args: str, timeout_seconds: int = 60):
        calls.append(args)
        if args[0] == "list":
            return []
        if args[0] == "start":
            raise SandboxProtocolError("malformed start reply")
        if args[0] == "stop":
            return {}
        raise AssertionError("guest execution must not start")

    adapter._cli = cli  # type: ignore[method-assign]
    with pytest.raises(SandboxProtocolError, match="malformed start reply"):
        adapter._run_blocking(prepared.request, CancellationToken())
    assert tuple(item[0] for item in calls) == ("list", "start", "stop", "list")


def test_windows_adapter_requires_stop_inventory_disappearance(case) -> None:
    prepared = _prepare(case)
    adapter = WindowsSandbox(prepared=prepared)
    adapter._owned = True

    def cli(*args: str, timeout_seconds: int = 60):
        if args[0] == "stop":
            return None
        if args[0] == "list":
            return {"WindowsSandboxEnvironments": [{"Id": str(prepared.request.run_id)}]}
        raise AssertionError("unexpected CLI operation")

    adapter._cli = cli  # type: ignore[method-assign]
    with pytest.raises(SandboxProtocolError, match="remains in inventory"):
        adapter._stop_owned()
    assert adapter._owned


def test_windows_adapter_consumes_only_bound_mailbox_and_stops(case) -> None:
    prepared = _prepare(case)
    adapter = WindowsSandbox(prepared=prepared)
    calls: list[tuple[str, ...]] = []
    empty = hashlib.sha256(b"").hexdigest()
    command = SandboxCommandResult(
        command_id="pytest",
        status=SandboxCommandStatus.PASS,
        exit_code=0,
        duration_ms=1,
        stdout_base64="",
        stderr_base64="",
        stdout_sha256=empty,
        stderr_sha256=empty,
        stdout_truncated=False,
        stderr_truncated=False,
    )
    request = prepared.request
    result = build_sandbox_result(
        run_id=request.run_id,
        operation_id=request.operation_id,
        session_id=request.session_id,
        attempt_id=request.attempt_id,
        nonce=request.nonce,
        request_hash=request.request_hash,
        source_hash=request.source_hash,
        policy_hash=request.policy_hash,
        environment_hash=request.environment_hash,
        started_at=request.created_at,
        finished_at=request.created_at,
        commands=(command.model_dump(mode="json"),),
        source_unchanged=True,
        process_tree_stopped=True,
        error_class=None,
    )
    inventory_count = 0

    def cli(*args: str, timeout_seconds: int = 60):
        nonlocal inventory_count
        calls.append(args)
        if args[0] == "list":
            inventory_count += 1
            return [{"id": str(request.run_id)}] if inventory_count == 2 else []
        if args[0] == "start":
            return {"id": str(request.run_id)}
        if args[0] == "exec":
            if r"C:\LocalForgeInput\exporter.exe" in args:
                (prepared.output_root / "result.json").write_bytes(canonical_json_bytes(result))
            else:
                assert not tuple(prepared.output_root.iterdir())
            return {"exitCode": 0}
        if args[0] == "share":
            assert not tuple(prepared.output_root.iterdir())
            return None
        if args[0] == "stop":
            return {}
        raise AssertionError("unexpected CLI operation")

    adapter._cli = cli  # type: ignore[method-assign]
    assert adapter._run_blocking(request, CancellationToken()) == result
    assert (prepared.run_root / "sandbox.wsb").read_text(encoding="utf-8") == sandbox_config_xml(prepared)
    assert tuple(item[0] for item in calls) == ("list", "start", "list", "exec", "share", "exec", "stop", "list")
    assert "--command" in calls[3]
    assert r"C:\LocalForgeInput\runner.exe" in calls[3]
    assert r"C:\LocalForgeInput\exporter.exe" in calls[5]


def test_git_tree_attestation_matches_git_raw_tree(case, tmp_path: Path) -> None:
    source = case[1]
    expected = git_tree_sha(source, case[4].entries, oid_hex_length=40)
    repo = tmp_path / "tree-repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    data = (source / "src" / "app.py").read_bytes()
    blob = subprocess.run(
        ["git", "-C", str(repo), "hash-object", "-w", "--stdin"],
        input=data, stdout=subprocess.PIPE, check=True,
    ).stdout.decode().strip()
    inner = subprocess.run(
        ["git", "-C", str(repo), "mktree"],
        input=f"100644 blob {blob}\tapp.py\n".encode(),
        stdout=subprocess.PIPE, check=True,
    ).stdout.decode().strip()
    outer = subprocess.run(
        ["git", "-C", str(repo), "mktree"],
        input=f"040000 tree {inner}\tsrc\n".encode(),
        stdout=subprocess.PIPE, check=True,
    ).stdout.decode().strip()
    assert expected == outer


def test_source_inventory_rejects_unlisted_file_before_staging(case) -> None:
    (case[1] / "src" / "extra.py").write_text("unlisted\n")
    with pytest.raises(SandboxProtocolError, match="inventory"):
        _prepare(case)


def test_verifier_maps_trusted_result_and_stores_hashed_output(case) -> None:
    state, _, runtime, runner, snapshot, environment = case

    class Backend:
        async def run(self, request, *, cancel):
            stdout = b"1 passed\n"
            command = SandboxCommandResult(
                command_id="pytest",
                status=SandboxCommandStatus.PASS,
                exit_code=0,
                duration_ms=12,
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
                started_at=request.created_at,
                finished_at=request.created_at,
                commands=(command.model_dump(mode="json"),),
                source_unchanged=True,
                process_tree_stopped=True,
                error_class=None,
            )

    verifier = Verifier(
        state_root=state,
        runtime_root=runtime,
        environment_entries=environment,
        runner_path=runner,
        expected_runner_sha256=hashlib.sha256(runner.read_bytes()).hexdigest(),
        backend_factory=lambda prepared: Backend(),
    )
    outcome = asyncio.run(
        verifier.verify(
            snapshot=snapshot,
            session_id=SESSION,
            policy=build_python_profile(),
            command_ids=("pytest",),
            cancel=CancellationToken(),
        )
    )
    assert outcome.status is VerificationStatus.PASS
    assert outcome.source_tree_sha == git_tree_sha(case[1], case[4].entries, oid_hex_length=40)
    assert outcome.commands[0].stdout is not None
    assert (state / outcome.commands[0].stdout.relative_path).read_bytes() == b"1 passed\n"
