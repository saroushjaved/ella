"""Copy verified source and a Linux image identity, never Windows runtimes."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from localforge.errors import SandboxProtocolError
from localforge.linux_executor.contracts import load_identity
from localforge.sandbox.protocol import SandboxLimits, build_sandbox_request
from localforge.sandbox.staging import (
    PreparedSandboxRun,
    _stage_entries,
    _verify_inventory,
    git_tree_sha,
)
from localforge.security import inspect_directory, read_verified_regular_file
from localforge.serialization import canonical_json_bytes


def prepare_linux_run(*, state_root, snapshot, policy, command_ids, runtime_root,
                      environment_entries, runner_path, expected_runner_sha256,
                      session_id, run_id=None, created_at=None, limits=None):
    root = Path(os.path.abspath(state_root))
    inspect_directory(root, trusted_root=root)
    run = run_id or uuid4()
    if run.version != 4 or session_id.version != 4:
        raise ValueError('Linux run and session IDs must be UUID4')
    if not command_ids or len(command_ids) != len(set(command_ids)):
        raise SandboxProtocolError('Linux check IDs must be nonempty and unique')
    if any(policy.get_check(identifier) is None for identifier in command_ids):
        raise SandboxProtocolError('Linux check absent from protected policy')
    if tuple(entry.path for entry in environment_entries) != ('identity.json',):
        raise SandboxProtocolError('Linux runtime must contain exactly its pinned identity')
    _verify_inventory(runtime_root, environment_entries, runtime=True)
    identity = load_identity(Path(runtime_root) / 'identity.json')
    _, _, digest = read_verified_regular_file(Path(runner_path), max_bytes=4 * 1024**2,
                                               expected_sha256=expected_runner_sha256)
    if digest != identity.manager_sha256:
        raise SandboxProtocolError('Linux manager differs from the pinned identity')
    source_root = Path(snapshot.root_path)
    _verify_inventory(source_root, snapshot.entries, runtime=False)
    tree_sha = git_tree_sha(source_root, snapshot.entries, oid_hex_length=len(snapshot.source_revision))
    run_root = root / 'sandbox-runs' / str(run)
    run_root.parent.mkdir(exist_ok=True)
    run_root.mkdir(exist_ok=False)
    input_root, output_root = run_root / 'input', run_root / 'output'
    input_root.mkdir()
    output_root.mkdir()
    _stage_entries(source_root, input_root / 'source', snapshot.entries, runtime=False)
    _stage_entries(runtime_root, input_root / 'runtime', environment_entries, runtime=True)
    timestamp = created_at or datetime.now(UTC)
    effective_limits = limits or SandboxLimits()
    request = build_sandbox_request(run_id=run, operation_id=snapshot.operation_id,
        session_id=session_id, attempt_id=snapshot.attempt_id, nonce=os.urandom(32).hex(),
        source_revision=snapshot.source_revision, tree_sha=tree_sha,
        source_manifest_hash=snapshot.manifest_hash, policy=policy,
        environment_entries=environment_entries, runner_sha256=digest,
        created_at=timestamp, expires_at=timestamp + timedelta(seconds=effective_limits.wall_time_seconds),
        source_entries=snapshot.entries, command_ids=command_ids, limits=effective_limits)
    (input_root / 'request.json').write_bytes(canonical_json_bytes(request))
    (input_root / 'policy.json').write_bytes(canonical_json_bytes(policy))
    (run_root / 'backend.json').write_bytes(canonical_json_bytes(identity))
    _verify_inventory(source_root, snapshot.entries, runtime=False)
    return PreparedSandboxRun(request, run_root, input_root, output_root)
