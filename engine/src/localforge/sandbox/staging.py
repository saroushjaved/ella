"""Conductor-owned, Git-free Sandbox input staging and tree attestation."""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

from localforge.errors import SandboxProtocolError, SandboxUnavailableError
from localforge.profiles import PythonProfile
from localforge.repository.exchange import SnapshotEntry, SnapshotManifest
from localforge.security import (
    copy_verified_regular_file,
    inspect_directory,
    inspect_regular_file,
    read_verified_regular_file,
    validate_path_set,
)
from localforge.serialization import canonical_json_bytes
from localforge.tools.workspace import WorkspaceLimits, scan_workspace, workspace_path
from localforge.sandbox.protocol import SandboxLimits, SandboxRequest, build_sandbox_request


def git_tree_sha(root: Path, entries: tuple[SnapshotEntry, ...], *, oid_hex_length: int) -> str:
    """Compute Git's raw tree object ID from verified snapshot bytes."""

    if oid_hex_length not in (40, 64):
        raise ValueError("Git object IDs must be SHA-1 or SHA-256")
    algorithm = hashlib.sha1 if oid_hex_length == 40 else hashlib.sha256
    files: dict[str, tuple[str, str]] = {}
    directories: dict[str, set[str]] = {"": set()}
    for entry in entries:
        parts = entry.path.split("/")
        for index, part in enumerate(parts):
            parent = "/".join(parts[:index])
            directories.setdefault(parent, set()).add(part)
            if index < len(parts) - 1:
                directories.setdefault("/".join(parts[: index + 1]), set())
        data, _, digest = read_verified_regular_file(
            workspace_path(root, entry.path),
            trusted_root=root,
            max_bytes=entry.byte_length,
            expected_size=entry.byte_length,
            expected_sha256=entry.sha256,
        )
        if digest != entry.sha256:
            raise SandboxProtocolError("source blob changed while hashing")
        body = b"blob " + str(len(data)).encode("ascii") + b"\0" + data
        files[entry.path] = (entry.mode, algorithm(body).hexdigest())

    def tree_id(directory: str) -> str:
        records: list[tuple[bytes, bytes]] = []
        for name in directories[directory]:
            child = f"{directory}/{name}" if directory else name
            if child in directories:
                mode, oid = "40000", tree_id(child)
                key = (name + "/").encode("utf-8")
            else:
                mode, oid = files[child]
                key = name.encode("utf-8")
            record = mode.encode("ascii") + b" " + name.encode("utf-8") + b"\0" + bytes.fromhex(oid)
            records.append((key, record))
        contents = b"".join(record for _, record in sorted(records, key=lambda item: item[0]))
        return algorithm(b"tree " + str(len(contents)).encode("ascii") + b"\0" + contents).hexdigest()

    return tree_id("")


@dataclass(frozen=True, slots=True)
class PreparedSandboxRun:
    request: SandboxRequest
    run_root: Path
    input_root: Path
    output_root: Path


def _verify_inventory(root: Path, entries: tuple[SnapshotEntry, ...], *, runtime: bool) -> None:
    policy = (
        WorkspaceLimits(max_files=10_000, max_file_bytes=256 * 1024 * 1024, max_total_bytes=2 * 1024 * 1024 * 1024)
        if runtime
        else WorkspaceLimits()
    )
    observed = scan_workspace(root, limits=policy, allow_worktree_git_pointer=False)
    expected = {(entry.path, entry.sha256, entry.byte_length) for entry in entries}
    actual = {(entry.path, entry.sha256, entry.byte_length) for entry in observed.files}
    if actual != expected:
        raise SandboxProtocolError("staged inventory differs from the protected manifest")


def _stage_entries(source_root: Path, target_root: Path, entries: tuple[SnapshotEntry, ...], *, runtime: bool) -> None:
    inspect_directory(source_root, trusted_root=source_root)
    target_root.mkdir(parents=True, exist_ok=False)
    inspect_directory(target_root, trusted_root=target_root)
    _verify_inventory(source_root, entries, runtime=runtime)
    for entry in entries:
        copy_verified_regular_file(
            workspace_path(source_root, entry.path),
            workspace_path(target_root, entry.path),
            expected_size=entry.byte_length,
            expected_sha256=entry.sha256,
            trusted_root=source_root,
            destination_root=target_root,
        )
    _verify_inventory(target_root, entries, runtime=runtime)
    _verify_inventory(source_root, entries, runtime=runtime)


def prepare_sandbox_run(
    *,
    state_root: Path,
    snapshot: SnapshotManifest,
    policy: PythonProfile,
    command_ids: tuple[str, ...],
    runtime_root: Path,
    environment_entries: tuple[SnapshotEntry, ...],
    runner_path: Path,
    expected_runner_sha256: str,
    session_id: UUID,
    run_id: UUID | None = None,
    created_at: datetime | None = None,
    limits: SandboxLimits | None = None,
) -> PreparedSandboxRun:
    """Copy only verified input bytes into an ID-derived per-run directory."""

    root = Path(os.path.abspath(os.fspath(state_root)))
    inspect_directory(root, trusted_root=root)
    run = run_id or uuid4()
    if run.version != 4 or session_id.version != 4:
        raise ValueError("Sandbox run and session IDs must be UUID4")
    if not command_ids or len(command_ids) != len(set(command_ids)):
        raise SandboxProtocolError("Sandbox check IDs must be nonempty and unique")
    validate_path_set(tuple(entry.path for entry in environment_entries))
    if not any(entry.path == "python/python.exe" for entry in environment_entries):
        raise SandboxUnavailableError("pinned Sandbox runtime lacks python/python.exe")
    if any(policy.get_check(command_id) is None for command_id in command_ids):
        raise SandboxProtocolError("requested check is absent from protected policy")
    if any(policy.get_check(command_id).executable == "ruff" for command_id in command_ids):
        if not any(entry.path == "ruff/ruff.exe" for entry in environment_entries):
            raise SandboxUnavailableError("pinned Sandbox runtime lacks ruff/ruff.exe")

    source_root = Path(snapshot.root_path)
    inspect_directory(source_root, trusted_root=source_root)
    _verify_inventory(source_root, snapshot.entries, runtime=False)
    tree_sha = git_tree_sha(source_root, snapshot.entries, oid_hex_length=len(snapshot.source_revision))
    runner = Path(os.path.abspath(os.fspath(runner_path)))
    inspect_regular_file(runner)
    runner_bytes, _, runner_sha256 = read_verified_regular_file(
        runner, max_bytes=256 * 1024 * 1024
    )
    if not runner_bytes:
        raise SandboxUnavailableError("guest runner artifact is empty")
    if runner_sha256 != expected_runner_sha256:
        raise SandboxUnavailableError("guest runner differs from its pinned hash")

    run_root = root / "sandbox-runs" / str(run)
    run_root.parent.mkdir(exist_ok=True)
    run_root.mkdir(exist_ok=False)
    input_root = run_root / "input"
    output_root = run_root / "output"
    input_root.mkdir()
    output_root.mkdir()
    _stage_entries(source_root, input_root / "source", snapshot.entries, runtime=False)
    _stage_entries(runtime_root, input_root / "runtime", environment_entries, runtime=True)
    copy_verified_regular_file(
        runner,
        input_root / "runner.exe",
        expected_size=len(runner_bytes),
        expected_sha256=runner_sha256,
        destination_root=input_root,
    )
    copy_verified_regular_file(
        runner,
        input_root / "exporter.exe",
        expected_size=len(runner_bytes),
        expected_sha256=runner_sha256,
        destination_root=input_root,
    )
    timestamp = created_at or datetime.now(timezone.utc)
    if timestamp.tzinfo is None:
        raise ValueError("Sandbox timestamp must be timezone aware")
    effective_limits = limits or SandboxLimits()
    request = build_sandbox_request(
        run_id=run,
        operation_id=snapshot.operation_id,
        session_id=session_id,
        attempt_id=snapshot.attempt_id,
        nonce=os.urandom(32).hex(),
        source_revision=snapshot.source_revision,
        tree_sha=tree_sha,
        source_manifest_hash=snapshot.manifest_hash,
        policy=policy,
        environment_entries=environment_entries,
        runner_sha256=runner_sha256,
        created_at=timestamp,
        expires_at=timestamp + timedelta(seconds=effective_limits.wall_time_seconds),
        source_entries=snapshot.entries,
        command_ids=command_ids,
        limits=effective_limits,
    )
    (input_root / "request.json").write_bytes(canonical_json_bytes(request))
    (input_root / "policy.json").write_bytes(canonical_json_bytes(policy))
    _verify_inventory(source_root, snapshot.entries, runtime=False)
    _verify_inventory(runtime_root, environment_entries, runtime=True)
    return PreparedSandboxRun(request, run_root, input_root, output_root)
