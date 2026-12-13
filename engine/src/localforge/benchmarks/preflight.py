"""Prove native check execution before spending model tokens on a benchmark."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from localforge.conductor.runtime import QUALIFIED_RUNNER_HASH
from localforge.domain.execution import VerificationStatus
from localforge.models import CancellationToken
from localforge.profiles import build_python_profile
from localforge.repository.exchange import SnapshotEntry, build_snapshot_manifest
from localforge.repository.manager import RepositoryManager
from localforge.sandbox import SandboxLimits, WindowsSandbox
from localforge.security import read_verified_regular_file
from localforge.tools.workspace import scan_workspace, source_tree_hash
from localforge.verification import Verifier


class NativePreflightFailed(Exception):
    """Detailed private evidence remains under the trial's preflight directory."""


def fixed_probe_source(imports: tuple[str, ...], *, hold_seconds: int = 0) -> bytes:
    # Module names come exclusively from the hash-pinned benchmark catalog.
    text = ('import importlib\n' + ('import time\n' if hold_seconds else '') + '\n\n'
            'def test_native_runtime() -> None:\n'
            '    assert 2 + 3 == 5\n'
            f'    for name in {imports!r}:\n'
            '        assert importlib.import_module(name) is not None\n')
    if hold_seconds:
        text += f'    time.sleep({hold_seconds})\n'
    return text.encode('utf-8')


def _fixture(root: Path, imports: tuple[str, ...], *, hold_seconds: int = 0):
    repository, source = root / 'repo', root / 'source'
    repository.mkdir()
    source.mkdir()
    manager = RepositoryManager(repository, root / 'git-state')
    manager.admit(create_repo=True, integration_ref='refs/localforge/prerequisite')
    admitted = manager.require_admitted()
    for directory in (repository, source):
        (directory / 'test_runtime.py').write_bytes(fixed_probe_source(imports, hold_seconds=hold_seconds))
    manager.plumbing(admitted, ['add', '--', 'test_runtime.py'],
        work_tree=repository, index_file=admitted.index_path)
    tree = manager.plumbing(admitted, ['write-tree'], index_file=admitted.index_path).stdout.decode().strip()
    revision = manager.plumbing(admitted, ['commit-tree', tree, '-p', admitted.initial_sha],
        input_bytes=b'LocalForge fixed native prerequisite\n',
        environment=manager.identity_environment_at(datetime(2026, 9, 1, tzinfo=UTC))).stdout.decode().strip()
    entries = tuple(SnapshotEntry(path=item.path, sha256=item.sha256,
        byte_length=item.byte_length, mode=item.mode)
        for item in scan_workspace(source, allow_worktree_git_pointer=False).files)
    return build_snapshot_manifest(operation_id=uuid4(), project_id=uuid4(), task_id=uuid4(),
        attempt_id=uuid4(), source_revision=revision, root_path=source,
        entries=entries, created_at=datetime.now(UTC))


def prepare_probe(shared, spec, root, *, hold_seconds=0):
    if getattr(shared, 'execution_backend', 'windows_sandbox') == 'linux_docker':
        from localforge.linux_executor.verifier import LinuxVerifier
        expected_hash = shared.environment_hash_for(spec.profile)
        verifier = LinuxVerifier(state_root=root, assets_root=shared.assets_root,
            limits=SandboxLimits(wall_time_seconds=120))
        if verifier.environment_hash != expected_hash:
            raise ValueError('linux_prerequisite_environment_changed')
        snapshot = _fixture(root, spec.required_imports, hold_seconds=hold_seconds)
        return verifier, snapshot, expected_hash
    runtime, manifest_path, expected_hash = shared.environment_paths(
        spec.profile, shared.environment_hash_for(spec.profile))
    data, _, _ = read_verified_regular_file(manifest_path,
        trusted_root=shared.assets_root, max_bytes=8 * 1024 * 1024)
    manifest = json.loads(data)
    entries = tuple(SnapshotEntry.model_validate_json(json.dumps(item)) for item in manifest['entries'])
    if manifest['runtime_hash'] != expected_hash or source_tree_hash(entries) != expected_hash:
        raise ValueError('sandbox_runtime_unqualified')
    snapshot = _fixture(root, spec.required_imports, hold_seconds=hold_seconds)
    verifier = Verifier(state_root=root, runtime_root=runtime, environment_entries=entries,
        runner_path=shared.assets_root / 'build/guest-runner/LocalForge.GuestRunner.exe',
        expected_runner_sha256=QUALIFIED_RUNNER_HASH,
        backend_factory=lambda prepared: WindowsSandbox(prepared=prepared),
        limits=SandboxLimits(wall_time_seconds=120))
    return verifier, snapshot, expected_hash


async def verify_native_prerequisite(*, shared, spec, directory: Path,
                                     executor_sha256: str, settings_sha256: str):
    """Fresh fixed fixture, selected pinned image, ordinary verifier and teardown.

    Never reuse a prior pass: executable trust can change independently of source.
    No benchmark task, inference provider or cloud client is constructed here.
    """
    root = directory / 'native-preflight' / uuid4().hex
    root.mkdir(parents=True, exist_ok=False)
    evidence = {'schema_version': 1, 'status': 'running',
        'executor_sha256': executor_sha256, 'settings_sha256': settings_sha256,
        'runner_sha256': QUALIFIED_RUNNER_HASH, 'model_started': False,
        'started_at': datetime.now(UTC).isoformat()}
    path = root / 'result.json'
    path.write_text(json.dumps(evidence, indent=2) + '\n', encoding='utf-8')
    try:
        verifier, snapshot, expected_hash = await asyncio.to_thread(prepare_probe, shared, spec, root)
        evidence['environment_sha256'] = expected_hash
        evidence['execution_backend'] = getattr(shared, 'execution_backend', 'windows_sandbox')
        evidence['runner_sha256'] = verifier.expected_runner_sha256
        result = await verifier.verify(snapshot=snapshot, session_id=uuid4(),
            policy=build_python_profile(), command_ids=('compileall', 'pytest', 'ruff'),
            cancel=CancellationToken())
        evidence['verification'] = result.model_dump(mode='json')
        if result.status is not VerificationStatus.PASS:
            raise NativePreflightFailed('native prerequisite checks failed')
        evidence['status'] = 'passed'
    except Exception as exc:
        evidence.update(status='failed', error_type=type(exc).__name__)
        raise NativePreflightFailed('native_prerequisite_failed') from exc
    finally:
        evidence['finished_at'] = datetime.now(UTC).isoformat()
        path.write_text(json.dumps(evidence, indent=2) + '\n', encoding='utf-8')
    return path
