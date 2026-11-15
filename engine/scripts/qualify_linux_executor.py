"""Qualify the provisioned Linux backend with fixed fixtures, without model calls.

Every run uses a fresh retained root. Qualification is published only after all
probes pass, the implementation remains unchanged, and raw evidence is hashed.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import io
import json
import subprocess
import tarfile
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from localforge.benchmarks.harness import implementation_hash
from localforge.conductor.owner_lock import StateRootOwner
from localforge.conductor.recovery_records import SandboxOwnershipRecord, read_record
from localforge.domain.execution import VerificationStatus
from localforge.errors import SandboxCancelledError, SandboxProtocolError
from localforge.linux_executor.backend import LinuxDockerSandbox
from localforge.linux_executor.staging import prepare_linux_run
from localforge.linux_executor.transport import SSHTransport, ssh_argv
from localforge.linux_executor.verifier import LinuxVerifier
from localforge.models import CancellationToken
from localforge.profiles import PythonProfileConfig, TrustedCheck, build_python_profile
from localforge.repository.exchange import SnapshotEntry, build_snapshot_manifest
from localforge.sandbox import SandboxLimits
from localforge.sandbox.protocol import build_sandbox_result
from localforge.serialization import canonical_json_bytes
from localforge.tools.workspace import scan_workspace


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def snapshot(root, files):
    root.mkdir(parents=True, exist_ok=False)
    for name, content in files.items():
        (root / name).write_bytes(content)
    entries = tuple(SnapshotEntry(path=item.path, sha256=item.sha256,
        byte_length=item.byte_length, mode=item.mode) for item in
        scan_workspace(root, allow_worktree_git_pointer=False).files)
    return build_snapshot_manifest(operation_id=uuid4(), project_id=uuid4(),
        task_id=uuid4(), attempt_id=uuid4(), source_revision='1' * 40,
        root_path=root, entries=entries, created_at=datetime.now(UTC))


def profile(*checks):
    return build_python_profile(PythonProfileConfig(task_checks=checks))


class Qualification:
    def __init__(self, root, assets):
        self.root, self.assets = root, assets
        self.source = implementation_hash()
        self.checks, self.records = {}, []
        self.fixtures = assets / 'scripts/linux/qualification'

    def verifier(self, name, *, backend_factory=None):
        state = self.root / name
        state.mkdir(exist_ok=False)
        return LinuxVerifier(state_root=state, assets_root=self.assets,
            limits=SandboxLimits(memory_mb=512, wall_time_seconds=180),
            backend_factory=backend_factory)

    def prepare(self, verifier, frozen, policy, commands):
        return prepare_linux_run(state_root=verifier.state_root, snapshot=frozen,
            policy=policy, command_ids=commands, runtime_root=verifier.runtime_root,
            environment_entries=verifier.environment_entries, runner_path=verifier.runner_path,
            expected_runner_sha256=verifier.expected_runner_sha256,
            session_id=uuid4(), limits=verifier.limits)

    def record(self, name, value):
        self.records.append(name)
        (self.root / (name + '.json')).write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')

    def admin(self, verifier, command):
        connection = verifier.connection.model_copy(update={
            'identity_file': str(self.assets / 'build/linux-vm/credentials/admin')})
        argv = ssh_argv(connection)[:-1] + ['lfadmin@' + connection.host]
        result = subprocess.run([*argv, command], stdin=subprocess.DEVNULL,
            capture_output=True, check=True, timeout=20,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return result.stdout

    def inspect(self, verifier, request):
        # UUID-derived names are the only variable part of these trusted reads.
        name = 'lf-' + request.run_id.hex + '-0'
        command = ('sudo -n -u lfexec env XDG_RUNTIME_DIR=/run/user/1001 '
            'DOCKER_HOST=unix:///run/user/1001/docker.sock /usr/bin/docker container ls '
            '--all --no-trunc --format \'{{json .}}\' --filter name=^/' + name + '$')
        rows = [json.loads(line) for line in self.admin(verifier, command).splitlines()]
        return rows

    async def wait_running(self, verifier, prepared, task):
        for _ in range(60):
            if task.done():
                await task
                raise RuntimeError('check finished before live cancellation/recovery observation')
            rows = await asyncio.to_thread(self.inspect, verifier, prepared.request)
            if len(rows) == 1 and rows[0]['State'] == 'running':
                return rows
            await asyncio.sleep(.5)
        raise TimeoutError('live check did not reach running state')

    async def run(self):
        frozen = snapshot(self.root / 'fixed-source', {
            'test_isolation.py': (self.fixtures / 'test_isolation.py').read_bytes()})
        verifier = self.verifier('smoke')
        identity = verifier.identity
        result = await verifier.verify(snapshot=frozen, session_id=uuid4(),
            policy=build_python_profile(), command_ids=('compileall', 'pytest', 'ruff'),
            cancel=CancellationToken())
        self.record('smoke-result', result.model_dump(mode='json'))
        if result.status is not VerificationStatus.PASS:
            raise RuntimeError('smoke/isolation/network checks failed')
        self.checks.update(smoke=True, isolation=True, network=True)
        print('PASS smoke, isolation and denied network', flush=True)

        resource = snapshot(self.root / 'resource-source', {
            'resource_probe.py': (self.fixtures / 'resource_probe.py').read_bytes()})
        verifier = self.verifier('resources')
        result = await verifier.verify(snapshot=resource, session_id=uuid4(),
            policy=profile(TrustedCheck(command_id='task.resources', category='task',
                executable='python', argv=('resource_probe.py',), timeout_seconds=90)),
            command_ids=('task.resources',), cancel=CancellationToken())
        self.record('resource-result', result.model_dump(mode='json'))
        command = result.commands[0]
        evidence = verifier.state_root / command.stdout.relative_path
        if digest(evidence) != command.stdout.sha256:
            raise RuntimeError('resource output artifact changed')
        metrics = json.loads(evidence.read_bytes())
        # Docker records OOMKilled even when the deliberately overallocating
        # child is killed and the parent finishes its remaining assertions.
        # Keep that production environment-error classification intact.
        if (result.status not in {VerificationStatus.PASS, VerificationStatus.ENVIRONMENT_ERROR}
            or metrics.get('memory_max') != 512 * 1024**2 or metrics.get('pids_max') != 32
            or metrics.get('cpu_units') != 2 or metrics.get('memory_allocation_denied') is not True
            or metrics.get('process_creation_denied') is not True
            or not 1 <= metrics.get('spawned_before_denial', 0) < 32
            or metrics.get('cpu_throttled_periods', 0) <= 0):
            raise RuntimeError('resource enforcement probe failed')
        self.record('resource-observation', metrics)
        self.checks['resources'] = True
        print('PASS live memory, process and CPU limits', flush=True)

        verifier = self.verifier('output-timeout')
        policy = profile(
            TrustedCheck(command_id='task.output', category='task', executable='python',
                argv=('-c', 'import sys; print("x"*1000000); sys.stderr.write("e"*1000000)'),
                timeout_seconds=10, max_stdout_bytes=64, max_stderr_bytes=64),
            TrustedCheck(command_id='task.timeout', category='task', executable='python',
                argv=('-c', 'import subprocess,sys,time; subprocess.Popen([sys.executable,"-c","import time; time.sleep(120)"]); time.sleep(120)'),
                timeout_seconds=3))
        result = await verifier.verify(snapshot=frozen, session_id=uuid4(), policy=policy,
            command_ids=('task.output', 'task.timeout'), cancel=CancellationToken())
        self.record('output-timeout-result', result.model_dump(mode='json'))
        first, second = result.commands
        if (first.status is not VerificationStatus.PASS or not first.stdout.truncated
            or not first.stderr.truncated or second.status is not VerificationStatus.TIMEOUT):
            raise RuntimeError('output truncation or process-tree timeout failed')
        self.checks['output'] = True
        print('PASS bounded output and descendant timeout cleanup', flush=True)

        verifier = self.verifier('tamper')
        prepared = self.prepare(verifier, frozen, build_python_profile(), ('pytest',))
        real_transport = SSHTransport(verifier.connection)

        class CorruptArchive:
            def call(inner, header, **kwargs):
                if header['action'] == 'run':
                    archive = kwargs['archive']
                    corrupt = archive.with_name('corrupted-source.tar')
                    with tarfile.open(archive, 'r:') as incoming, tarfile.open(corrupt, 'w', format=tarfile.USTAR_FORMAT) as outgoing:
                        for member in incoming:
                            data = incoming.extractfile(member).read()
                            outgoing.addfile(member, io.BytesIO(b'x' * len(data)))
                    kwargs['archive'] = corrupt
                return real_transport.call(header, **kwargs)

        backend = LinuxDockerSandbox(prepared=prepared, identity=identity,
            connection=verifier.connection, transport=CorruptArchive())
        try:
            await backend.run(prepared.request, cancel=CancellationToken())
        except SandboxProtocolError:
            owner = read_record(prepared.run_root / 'ownership.json', 'sandbox_ownership',
                SandboxOwnershipRecord, state_root=verifier.state_root)
            if owner.state != 'stopped' or self.inspect(verifier, prepared.request):
                raise RuntimeError('tampered job cleanup was unproven')
            self.record('tamper-result', {'source_corruption_rejected': True,
                'ownership': owner.model_dump(mode='json'), 'remaining_containers': []})
        else:
            raise RuntimeError('guest accepted corrupted source')
        for fault in ('policy', 'manager_identity', 'result_nonce'):
            verifier = self.verifier('tamper-' + fault)
            prepared = self.prepare(verifier, frozen, build_python_profile(), ('pytest',))
            real_transport = SSHTransport(verifier.connection)

            class CorruptProtocol:
                def call(inner, header, *, _fault=fault, _transport=real_transport, **kwargs):
                    if header['action'] == 'run':
                        header = json.loads(json.dumps(header))
                        if _fault == 'policy':
                            header['policy']['manifest_hash'] = '0' * 64
                        elif _fault == 'manager_identity':
                            request = header['request']
                            request['runner_sha256'] = '0' * 64
                            del request['request_hash']
                            request['request_hash'] = hashlib.sha256(json.dumps(request,
                                sort_keys=True, separators=(',', ':'), ensure_ascii=False,
                                allow_nan=False).encode()).hexdigest()
                    raw = _transport.call(header, **kwargs)
                    if header['action'] == 'run' and _fault == 'result_nonce':
                        document = json.loads(raw)
                        del document['result_hash']
                        document['nonce'] = '0' * 64
                        return canonical_json_bytes(build_sandbox_result(**document))
                    return raw

            backend = LinuxDockerSandbox(prepared=prepared, identity=identity,
                connection=verifier.connection, transport=CorruptProtocol())
            try:
                await backend.run(prepared.request, cancel=CancellationToken())
            except SandboxProtocolError:
                owner = read_record(prepared.run_root / 'ownership.json', 'sandbox_ownership',
                    SandboxOwnershipRecord, state_root=verifier.state_root)
                if owner.state != 'stopped' or self.inspect(verifier, prepared.request):
                    raise RuntimeError('protocol tamper cleanup was unproven')
                self.record('tamper-' + fault + '-result', {'fault': fault, 'rejected': True,
                    'ownership': owner.model_dump(mode='json'), 'remaining_containers': []})
            else:
                raise RuntimeError('protocol tampering was accepted: ' + fault)
        self.checks['tamper'] = True
        print('PASS source/policy/manager/result tamper rejection and teardown', flush=True)

        hold = profile(TrustedCheck(command_id='task.hold', category='task', executable='python',
            argv=('-c', 'import time; time.sleep(120)'), timeout_seconds=120))
        for case in ('cancellation', 'recovery'):
            verifier = self.verifier(case)
            prepared = self.prepare(verifier, frozen, hold, ('task.hold',))
            backend = LinuxDockerSandbox(prepared=prepared, identity=identity, connection=verifier.connection)
            cancel = CancellationToken()
            task = None
            observation = {}
            try:
                with StateRootOwner(verifier.state_root) as first_owner:
                    task = asyncio.create_task(backend.run(prepared.request, cancel=cancel))
                    observation['running'] = await self.wait_running(verifier, prepared, task)
                    observation['first_owner_token'] = str(first_owner.owner_token)
                    if case == 'cancellation':
                        cancel.cancel('fixed live cancellation qualification')
                        try:
                            await task
                        except SandboxCancelledError:
                            observation['observed_exception'] = 'SandboxCancelledError'
                        else:
                            raise RuntimeError('cancellation was not reported')
                if case == 'recovery':
                    with StateRootOwner(verifier.state_root) as second_owner:
                        recovered = LinuxDockerSandbox(prepared=prepared, identity=identity,
                            connection=verifier.connection)
                        await asyncio.to_thread(recovered.stop_recovered_owned)
                        before = (prepared.run_root / 'ownership.json').read_bytes()
                        await asyncio.to_thread(recovered.stop_recovered_owned)
                        if before != (prepared.run_root / 'ownership.json').read_bytes():
                            raise RuntimeError('recovered cleanup was not idempotent')
                        observation.update(second_owner_token=str(second_owner.owner_token), idempotent_repeat=True)
                    await asyncio.gather(task, return_exceptions=True)
                if self.inspect(verifier, prepared.request):
                    raise RuntimeError('owned container remains after stop')
                observation['remaining_containers'] = []
                observation['ownership'] = json.loads((prepared.run_root / 'ownership.json').read_bytes())
                self.record(case + '-result', observation)
                self.checks[case] = True
                print('PASS live ' + case, flush=True)
            finally:
                cancel.cancel('qualification drain')
                if task is not None:
                    await asyncio.gather(task, return_exceptions=True)

        if implementation_hash() != self.source:
            raise RuntimeError('implementation changed during live qualification')
        artifacts = {path.relative_to(self.root).as_posix(): digest(path)
                     for path in self.root.rglob('*') if path.is_file()}
        record = {'schema_version': 1, 'backend': identity.backend, 'live': True,
            'implementation_sha256': self.source,
            'identity_sha256': hashlib.sha256(canonical_json_bytes(identity)).hexdigest(),
            'checks': self.checks, 'artifact_sha256': artifacts,
            'created_at': datetime.now(UTC).isoformat(), 'model_calls': 0, 'cloud_calls': 0}
        (self.root / 'qualification.json').write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
        # Publication is separate: operators inspect and retain this complete
        # root before installing its source-bound attestation at build/linux-vm.
        print('All Linux qualification probes passed: ' + str(self.root / 'qualification.json'), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--assets-root', type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    root = args.root.resolve()
    root.mkdir(parents=True, exist_ok=False)
    try:
        asyncio.run(Qualification(root, args.assets_root.resolve()).run())
    except Exception as exc:
        (root / 'failure.json').write_text(json.dumps({'error_type': type(exc).__name__,
            'error': str(exc), 'created_at': datetime.now(UTC).isoformat()}, indent=2) + '\n', encoding='utf-8')
        raise


if __name__ == '__main__':
    main()
