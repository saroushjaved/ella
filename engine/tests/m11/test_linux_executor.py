"""Linux protocol/security regressions; no VM or generated code runs here."""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import sys
import tarfile
import threading
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from localforge.benchmarks.catalog import load_project
from localforge.benchmarks.harness import (
    Configuration,
    LiveExecutor,
    PrerequisiteBlocked,
)
from localforge.conductor.recovery import RecoveryFenceError, RecoveryService
from localforge.conductor.recovery_records import SandboxOwnershipRecord, read_record
from localforge.config import SandboxSettings, Settings
from localforge.domain.execution import VerificationStatus
from localforge.errors import (
    SandboxCancelledError,
    SandboxProtocolError,
    SandboxUnavailableError,
)
from localforge.linux_executor.backend import LinuxDockerSandbox
from localforge.linux_executor.contracts import (
    LinuxConnection,
    LinuxIdentity,
    require_qualification,
)
from localforge.linux_executor.manager import (
    extract_source,
    validate_request,
    verify_source,
)
from localforge.linux_executor.policy import (
    container_names,
    create_argv,
    ownership_labels,
    require_owned,
    require_rootless_info,
)
from localforge.linux_executor.staging import prepare_linux_run
from localforge.linux_executor.transport import capture_bounded, ssh_argv
from localforge.models import CancellationToken
from localforge.profiles import build_python_profile
from localforge.repository.exchange import SnapshotEntry, build_snapshot_manifest
from localforge.sandbox.protocol import (
    SandboxCommandResult,
    SandboxCommandStatus,
    build_sandbox_result,
)
from localforge.serialization import canonical_json_bytes
from localforge.verification import Verifier


@pytest.fixture
def linux_case(tmp_path):
    state, source, runtime = (tmp_path / name for name in ('state', 'source', 'runtime'))
    for path in (state, source, runtime):
        path.mkdir()
    data = b"print('fixed fixture, not executed on Windows')\n"
    (source / 'app.py').write_bytes(data)
    runner = tmp_path / 'manager.py'
    runner.write_bytes(b'# fixed trusted manager fixture; never executed\n')
    identity = LinuxIdentity(vm_id=uuid4(), image_id='sha256:' + 'a' * 64,
        manager_sha256=hashlib.sha256(runner.read_bytes()).hexdigest(),
        wheel_sha256='b' * 64, docker_version='test-only')
    encoded = canonical_json_bytes(identity)
    (runtime / 'identity.json').write_bytes(encoded)
    environment = (SnapshotEntry(path='identity.json', sha256=hashlib.sha256(encoded).hexdigest(), byte_length=len(encoded)),)
    snapshot = build_snapshot_manifest(operation_id=uuid4(), project_id=uuid4(), task_id=uuid4(),
        attempt_id=uuid4(), source_revision='1' * 40, root_path=source,
        entries=(SnapshotEntry(path='app.py', sha256=hashlib.sha256(data).hexdigest(), byte_length=len(data)),),
        created_at=datetime.now(UTC))
    profile = build_python_profile()
    prepared = prepare_linux_run(state_root=state, snapshot=snapshot, policy=profile,
        command_ids=('pytest',), runtime_root=runtime, environment_entries=environment,
        runner_path=runner, expected_runner_sha256=identity.manager_sha256, session_id=uuid4())
    connection = LinuxConnection(ssh_path=sys.executable, ssh_sha256='c' * 64,
        identity_file=str(tmp_path / 'key'), known_hosts_file=str(tmp_path / 'known_hosts'),
        known_hosts_sha256='d' * 64)
    return prepared, identity, connection, snapshot, runner, environment, profile


class FakeTransport:
    def __init__(self, prepared, identity, *, tamper=False, wait=False):
        self.prepared, self.identity = prepared, identity
        self.calls, self.tamper, self.wait = [], tamper, wait
        self.started, self.stopped = threading.Event(), threading.Event()

    def call(self, header, **kwargs):
        action = header['action']
        self.calls.append(action)
        if action == 'health':
            return canonical_json_bytes(self.identity)
        if action == 'stop':
            self.stopped.set()
            return json.dumps({'stopped': True, 'request_hash': self.prepared.request.request_hash,
                               'vm_id': str(self.identity.vm_id)}).encode()
        if action == 'metrics':
            return json.dumps({'run_id': str(self.prepared.request.run_id),
                'request_hash': self.prepared.request.request_hash,
                'vm_id': str(self.identity.vm_id), 'cold_start_ms': 12}).encode()
        assert action == 'run'
        self.started.set()
        if self.wait:
            assert self.stopped.wait(5)
            raise SandboxProtocolError('simulated cancellation acknowledgement')
        request = self.prepared.request
        command = SandboxCommandResult(command_id='pytest', status=SandboxCommandStatus.PASS, exit_code=0,
            duration_ms=1, stdout_base64='', stderr_base64='', stdout_sha256=hashlib.sha256(b'').hexdigest(),
            stderr_sha256=hashlib.sha256(b'').hexdigest(), stdout_truncated=True, stderr_truncated=False)
        return canonical_json_bytes(build_sandbox_result(run_id=request.run_id, operation_id=request.operation_id,
            session_id=request.session_id, attempt_id=request.attempt_id,
            nonce='0' * 64 if self.tamper else request.nonce,
            request_hash=request.request_hash, source_hash=request.source_hash,
            policy_hash=request.policy_hash, environment_hash=request.environment_hash,
            started_at=datetime.now(UTC), finished_at=datetime.now(UTC),
            commands=[command], source_unchanged=True, process_tree_stopped=True, error_class=None))


def test_linux_staging_binds_identity_and_never_stages_pe_files(linux_case):
    prepared, identity, _, _, _, _, _ = linux_case
    assert (prepared.input_root / 'source/app.py').read_bytes().startswith(b'print(')
    assert not list(prepared.run_root.rglob('*.exe'))
    assert json.loads((prepared.run_root / 'backend.json').read_bytes())['vm_id'] == str(identity.vm_id)
    validate_request(prepared.request, identity)
    with pytest.raises(SandboxProtocolError, match='installed VM'):
        validate_request(prepared.request, identity.model_copy(update={'image_id': 'sha256:' + 'f' * 64}))


def test_linux_container_policy_has_fixed_offline_unprivileged_limits(linux_case):
    prepared, identity, *_ = linux_case
    request = prepared.request
    args = create_argv(request, identity, request.checks[0], 0,
        f'/var/lib/localforge/jobs/{request.run_id}/source')
    assert '--network=none' in args and '--read-only' in args
    assert '--user=65532:65532' in args and '--cap-drop=ALL' in args
    assert '--security-opt=no-new-privileges=true' in args and '--pull=never' in args
    assert '--cpus=2.00' in args and '--memory=2048m' in args and '--memory-swap=2048m' in args
    assert '--pids-limit=32' in args and '--log-driver=none' in args
    assert args[-4:] == [identity.image_id, '-m', 'pytest', '-q']
    assert args.count('--entrypoint=/opt/venv/bin/python') == 1
    assert not any('docker.sock' in item or 'privileged' in item or 'C:' in item for item in args)
    with pytest.raises(SandboxProtocolError, match='outside'):
        create_argv(request, identity, request.checks[0], 0, '/home/lfadmin')


@pytest.mark.parametrize('fault', ['request', 'session', 'vm', 'image', 'name'])
def test_linux_container_stop_refuses_unowned_objects(linux_case, fault):
    prepared, identity, *_ = linux_case
    name = container_names(prepared.request)[0]
    observed = {'Name': '/' + name, 'Image': identity.image_id,
                'Config': {'Labels': ownership_labels(prepared.request, identity)}}
    require_owned(observed, prepared.request, identity, name)
    if fault in {'request', 'session', 'vm'}:
        observed['Config']['Labels']['io.localforge.' + fault] = 'different'
    elif fault == 'image':
        observed['Image'] = 'sha256:' + '0' * 64
    else:
        observed['Name'] = '/unrelated-user-container'
    with pytest.raises(SandboxProtocolError, match='ownership'):
        require_owned(observed, prepared.request, identity, name)


@pytest.mark.parametrize('fault', ['rootful', 'cgroups', 'driver', 'cpu', 'seccomp', 'warnings', 'version'])
def test_linux_manager_refuses_silently_ignored_resource_limits(linux_case, fault):
    _, identity, *_ = linux_case
    info = {'CgroupVersion': '2', 'CgroupDriver': 'systemd', 'NCPU': 4,
            'ServerVersion': identity.docker_version, 'Warnings': [],
            'SecurityOptions': ['name=rootless', 'name=seccomp,profile=builtin']}
    require_rootless_info(info, identity)
    if fault == 'rootful': info['SecurityOptions'] = ['name=seccomp,profile=builtin']
    elif fault == 'cgroups': info['CgroupVersion'] = '1'
    elif fault == 'driver': info['CgroupDriver'] = 'none'
    elif fault == 'cpu': info['NCPU'] = 2
    elif fault == 'seccomp': info['SecurityOptions'] = ['name=rootless']
    elif fault == 'warnings': info['Warnings'] = ['limits ignored']
    else: info['ServerVersion'] = 'different'
    with pytest.raises(SandboxProtocolError, match='unavailable'):
        require_rootless_info(info, identity)


@pytest.mark.parametrize('fault', ['link', 'traversal', 'extra', 'bytes', 'missing'])
def test_linux_source_archive_rejects_unmanifested_or_unsafe_content(linux_case, tmp_path, fault):
    prepared, *_ = linux_case
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode='w', format=tarfile.USTAR_FORMAT) as archive:
        if fault != 'missing':
            member = tarfile.TarInfo('source/app.py' if fault != 'traversal' else 'source/../../escape')
            data = (prepared.input_root / 'source/app.py').read_bytes()
            if fault == 'bytes': data = b'x' * len(data)
            member.size = len(data)
            if fault == 'link': member.type, member.linkname = tarfile.SYMTYPE, '/etc/passwd'
            archive.addfile(member, io.BytesIO(data))
        if fault == 'extra': archive.addfile(tarfile.TarInfo('source/extra'))
    output.seek(0)
    root = tmp_path / 'extract'
    try:
        with pytest.raises(SandboxProtocolError): extract_source(output, root, prepared.request)
        assert not (tmp_path / 'escape').exists()
    finally:
        for path in root.rglob('*'):
            if path.is_file(): path.chmod(0o666)


def test_linux_archive_roundtrip_and_postrun_tamper_check(linux_case, tmp_path):
    prepared, identity, connection, *_ = linux_case
    adapter = LinuxDockerSandbox(prepared=prepared, identity=identity, connection=connection)
    archive = adapter._archive()
    root = tmp_path / 'extracted'
    with archive.open('rb') as stream:
        extract_source(stream, root, prepared.request)
    verify_source(root, prepared.request)
    file = root / 'app.py'
    file.chmod(0o666)
    file.write_bytes(b'changed')
    with pytest.raises(SandboxProtocolError, match='bytes changed'):
        verify_source(root, prepared.request)


def test_linux_host_validates_results_and_records_verified_cleanup(linux_case):
    prepared, identity, connection, *_ = linux_case
    transport = FakeTransport(prepared, identity)
    backend = LinuxDockerSandbox(prepared=prepared, identity=identity, connection=connection, transport=transport)
    result = asyncio.run(backend.run(prepared.request, cancel=CancellationToken()))
    assert result.commands[0].status is SandboxCommandStatus.PASS
    assert transport.calls == ['health', 'run', 'metrics', 'stop']
    assert backend.cold_start_ms == 12
    record = read_record(prepared.run_root / 'ownership.json', 'sandbox_ownership', SandboxOwnershipRecord,
                         state_root=prepared.run_root.parent.parent)
    assert record.state == 'stopped'
    backend.stop_recovered_owned()
    assert transport.calls.count('stop') == 1


def test_linux_host_rejects_forged_result_but_still_stops_owned_job(linux_case):
    prepared, identity, connection, *_ = linux_case
    transport = FakeTransport(prepared, identity, tamper=True)
    backend = LinuxDockerSandbox(prepared=prepared, identity=identity, connection=connection, transport=transport)
    with pytest.raises(SandboxProtocolError, match='nonce'):
        asyncio.run(backend.run(prepared.request, cancel=CancellationToken()))
    assert transport.stopped.is_set()
    assert not (prepared.output_root / 'result.json').exists()


@pytest.mark.parametrize('fault', ['run_id', 'request_hash', 'vm_id', 'negative', 'boolean', 'huge', 'extra'])
def test_linux_startup_metrics_reject_wrong_identity_or_invalid_duration(linux_case, fault):
    prepared, identity, connection, *_ = linux_case

    class CorruptMetrics(FakeTransport):
        def call(self, header, **kwargs):
            raw = super().call(header, **kwargs)
            if header['action'] != 'metrics':
                return raw
            data = json.loads(raw)
            if fault in {'run_id', 'request_hash', 'vm_id'}: data[fault] = 'different'
            elif fault == 'negative': data['cold_start_ms'] = -1
            elif fault == 'boolean': data['cold_start_ms'] = True
            elif fault == 'huge': data['cold_start_ms'] = 999999999
            else: data['extra'] = 0
            return json.dumps(data).encode()

    transport = CorruptMetrics(prepared, identity)
    backend = LinuxDockerSandbox(prepared=prepared, identity=identity, connection=connection, transport=transport)
    with pytest.raises(SandboxProtocolError, match='startup metrics'):
        asyncio.run(backend.run(prepared.request, cancel=CancellationToken()))
    assert transport.stopped.is_set() and backend.cold_start_ms is None


def test_linux_cancel_drains_transport_and_stops_once(linux_case):
    prepared, identity, connection, *_ = linux_case
    transport = FakeTransport(prepared, identity, wait=True)
    backend = LinuxDockerSandbox(prepared=prepared, identity=identity, connection=connection, transport=transport)

    async def scenario():
        cancel = CancellationToken()
        task = asyncio.create_task(backend.run(prepared.request, cancel=cancel))
        assert await asyncio.to_thread(transport.started.wait, 5)
        cancel.cancel('operator canceled')
        with pytest.raises(SandboxCancelledError): await task

    asyncio.run(scenario())
    assert transport.calls.count('stop') == 1


def test_ssh_disables_implicit_configuration_agent_forwarding_and_tofu(linux_case):
    _, _, connection, *_ = linux_case
    args = ssh_argv(connection)
    assert 'StrictHostKeyChecking=yes' in args and 'IdentityAgent=none' in args
    assert 'BatchMode=yes' in args and 'ClearAllForwardings=yes' in args
    assert 'ProxyCommand=none' in args and 'ForwardAgent=no' in args
    assert args[-1] == 'lfexec@192.168.241.2'
    with pytest.raises(ValidationError):
        LinuxConnection.model_validate({**connection.model_dump(), 'host': '127.0.0.1'})


def test_output_capture_drains_but_bounds_retained_bytes():
    source, output, overflow = io.BytesIO(b'x' * 1_000_000), bytearray(), [False]
    capture_bounded(source, 127, output, overflow)
    assert output == b'x' * 127 and overflow[0] is True
    assert source.tell() == 1_000_000


def test_ssh_transport_preserves_windows_programdata_without_credentials(linux_case, monkeypatch):
    from localforge.linux_executor import transport

    _, _, connection, *_ = linux_case
    monkeypatch.setenv('ProgramData', 'C:/ProgramData')
    monkeypatch.setenv('OPENAI_API_KEY', 'must-not-reach-ssh')
    monkeypatch.setenv('SSH_AUTH_SOCK', 'must-not-reach-ssh')
    observed = {}

    class Process:
        returncode = 0
        stdin, stdout, stderr = io.BytesIO(), io.BytesIO(b'health'), io.BytesIO()
        def poll(self): return 0
        def wait(self, timeout=None): return 0

    def launch(*args, **kwargs):
        observed.update(kwargs['env'])
        return Process()

    monkeypatch.setattr(transport, 'read_verified_regular_file', lambda *args, **kwargs: None)
    monkeypatch.setattr(transport.subprocess, 'Popen', launch)
    assert transport.SSHTransport(connection).call({'action': 'health'}) == b'health'
    assert {key.upper(): value for key, value in observed.items()}['PROGRAMDATA'] == 'C:/ProgramData'
    assert not any(name.upper().startswith(('OPENAI_', 'SSH_')) for name in observed)


def test_linux_manager_waits_for_small_clock_skew_and_rejects_large_skew(linux_case, monkeypatch):
    from datetime import timedelta

    from localforge.linux_executor import manager

    prepared, *_ = linux_case
    current = [prepared.request.created_at - timedelta(seconds=1)]
    sleeps = []

    class Clock:
        @staticmethod
        def now(_zone): return current[0]

    def advance(seconds):
        sleeps.append(seconds)
        current[0] += timedelta(seconds=seconds)

    monkeypatch.setattr(manager, 'datetime', Clock)
    monkeypatch.setattr(manager.time, 'sleep', advance)
    manager.wait_for_request_clock(prepared.request)
    assert current[0] >= prepared.request.created_at and sum(sleeps) == pytest.approx(1)
    current[0] = prepared.request.created_at - timedelta(seconds=6)
    with pytest.raises(SandboxProtocolError, match='clocks'):
        manager.wait_for_request_clock(prepared.request)


@pytest.mark.parametrize('fault', ['none', 'create_timeout', 'launch_failure', 'cleanup_failure'])
def test_linux_manager_always_controls_only_owned_containers_and_drains_streams(linux_case, monkeypatch, fault):
    from localforge.linux_executor import manager

    prepared, identity, *_ = linux_case
    request = prepared.request
    name = container_names(request)[0]
    observed = None
    calls = []

    class Process:
        def __init__(self):
            self.stdout, self.stderr = io.BytesIO(b'x' * (1024**2 + 1)), io.BytesIO(b'')
        def poll(self): return 0
        def wait(self, timeout=None): return 0

    process = Process()

    def control(*args):
        nonlocal observed
        calls.append(args[0])
        if args[0] == 'create':
            observed = {'Name': '/' + name, 'Image': identity.image_id,
                'Config': {'Labels': ownership_labels(request, identity)},
                'State': {'Running': False, 'ExitCode': 0, 'OOMKilled': False, 'Error': '',
                          'StartedAt': datetime.now(UTC).isoformat()}}
            if fault == 'create_timeout': raise TimeoutError('daemon accepted create, then CLI timed out')
        elif args[:3] == ('container', 'rm', '--force'):
            if fault == 'cleanup_failure': raise SandboxProtocolError('daemon unavailable during cleanup')
            observed = None
        return b''

    def launch(*args, **kwargs):
        if fault == 'launch_failure': raise OSError('fixed Docker CLI launch failed')
        return process

    # Only normalize the source spelling for this Windows-hosted unit test.
    real_create = create_argv
    monkeypatch.setattr(manager, 'create_argv', lambda req, ident, check, index, source:
        real_create(req, ident, check, index, f'/var/lib/localforge/jobs/{req.run_id}/source'))
    monkeypatch.setattr(manager, 'docker', control)
    monkeypatch.setattr(manager, 'inspect_container', lambda _: observed)
    monkeypatch.setattr(manager.subprocess, 'Popen', launch)
    if fault == 'none':
        samples = []
        result = manager.run_check(request, identity, 0, Path('/var/lib/localforge/jobs') / str(request.run_id),
            cold_start_samples=samples)
        assert result.status is SandboxCommandStatus.PASS and result.stdout_truncated is True
        assert len(samples) == 1 and samples[0] >= 0
        assert process.stdout.closed and process.stderr.closed
    else:
        with pytest.raises((OSError, SandboxProtocolError)):
            manager.run_check(request, identity, 0, Path('/var/lib/localforge/jobs') / str(request.run_id))
        if fault == 'cleanup_failure':
            assert process.stdout.closed and process.stderr.closed
    assert calls[0] == 'create' and calls[-1] == 'container'
    if fault != 'cleanup_failure': assert observed is None


def test_linux_unqualified_backend_and_benchmarks_fail_before_any_execution(linux_case, tmp_path):
    _, identity, *_ = linux_case
    with pytest.raises(SandboxUnavailableError, match='live qualification'):
        require_qualification(tmp_path, identity)
    executor = LiveExecutor(assets_root=tmp_path,
        settings=Settings(sandbox=SandboxSettings(backend='linux_docker')))
    with pytest.raises(PrerequisiteBlocked, match='linux_benchmark_qualification_pending'):
        executor.preflight(load_project('expense_cli'), Configuration(workers=1, reviewer=False, supervisor=False))
    assert executor.shared.server is None


def test_default_windows_recovery_does_not_interpret_linux_ownership(linux_case):
    prepared, *_ = linux_case
    with pytest.raises(RecoveryFenceError, match='Linux ownership'):
        RecoveryService._stop_windows_owned(prepared)


def test_existing_verifier_preserves_guest_output_truncation(linux_case):
    prepared, identity, _connection, snapshot, runner, environment, profile = linux_case

    class Backend:
        async def run(self, request, *, cancel):
            transport = FakeTransport(type('Prepared', (), {'request': request})(), identity)
            from localforge.sandbox.protocol import SandboxResult
            return SandboxResult.model_validate_json(transport.call({'action': 'run'}))

    verifier = Verifier(state_root=prepared.run_root.parent.parent,
        runtime_root=prepared.input_root / 'runtime', environment_entries=environment,
        runner_path=runner, expected_runner_sha256=identity.manager_sha256,
        backend_factory=lambda _: Backend(), prepare_run=prepare_linux_run)
    result = asyncio.run(verifier.verify(snapshot=snapshot, session_id=uuid4(), policy=profile,
        command_ids=('pytest',), cancel=CancellationToken()))
    assert result.status is VerificationStatus.PASS
    assert result.commands[0].stdout.truncated is True
