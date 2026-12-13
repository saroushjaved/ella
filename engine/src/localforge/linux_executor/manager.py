"""Trusted forced-command entry point installed read-only in the Linux VM.

It owns Docker and result capture. Project code sees only read-only /source and
bounded private tmpfs, never this process, its ledger, transport, or engine socket.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tarfile
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

from localforge.errors import LocalForgeError, SandboxProtocolError
from localforge.linux_executor.contracts import LinuxIdentity, load_identity
from localforge.linux_executor.policy import (
    container_names,
    create_argv,
    require_owned,
    require_rootless_info,
)
from localforge.linux_executor.transport import capture_bounded
from localforge.profiles import PythonProfile
from localforge.repository.exchange import SnapshotEntry
from localforge.sandbox.protocol import (
    MAX_MAILBOX_BYTES,
    SandboxCommandResult,
    SandboxCommandStatus,
    SandboxRequest,
    _reject_duplicate_pairs,
    build_sandbox_result,
)
from localforge.serialization import canonical_json_bytes
from localforge.tools.workspace import source_tree_hash

JOBS = Path('/var/lib/localforge/jobs')
IDENTITY = Path('/etc/localforge/identity.json')


def docker(*args: str):
    completed = subprocess.run(['/usr/bin/docker', *args], stdin=subprocess.DEVNULL,
        capture_output=True, timeout=15, env=docker_environment(), check=False)
    if len(completed.stdout) > MAX_MAILBOX_BYTES or len(completed.stderr) > 65536:
        raise SandboxProtocolError('Docker control output exceeds bounds')
    if completed.returncode:
        raise SandboxProtocolError('Docker control operation failed')
    return completed.stdout


def docker_environment() -> dict[str, str]:
    return {'PATH': '/usr/bin:/bin', 'HOME': '/home/lfexec', 'LANG': 'C.UTF-8',
            'XDG_RUNTIME_DIR': '/run/user/1001',
            'DOCKER_HOST': 'unix:///run/user/1001/docker.sock'}


def inspect_container(name: str) -> dict | None:
    names = docker('container', 'ls', '--all', '--format', '{{.Names}}').decode().splitlines()
    if name not in names:
        return None
    document = json.loads(docker('container', 'inspect', name))
    if not isinstance(document, list) or len(document) != 1:
        raise SandboxProtocolError('invalid Docker container inspection')
    return document[0]


def remove_owned(request: SandboxRequest, identity: LinuxIdentity) -> None:
    for name in container_names(request):
        observed = inspect_container(name)
        if observed is not None:
            require_owned(observed, request, identity, name)
            docker('container', 'rm', '--force', name)
        if inspect_container(name) is not None:
            raise SandboxProtocolError('owned container disappearance is unproven')


def validate_request(request: SandboxRequest, identity: LinuxIdentity) -> None:
    encoded = canonical_json_bytes(identity)
    entry = SnapshotEntry(path='identity.json', sha256=hashlib.sha256(encoded).hexdigest(), byte_length=len(encoded))
    if (request.environment_entries != (entry,)
        or request.environment_hash != source_tree_hash((entry,))
        or request.runner_sha256 != identity.manager_sha256):
        raise SandboxProtocolError('request does not bind the installed VM/image/manager')
    if (len(request.source_entries) > 10000
        or any(item.byte_length > 16 * 1024**2 for item in request.source_entries)
        or sum(item.byte_length for item in request.source_entries) > 256 * 1024**2):
        raise SandboxProtocolError('source archive exceeds Linux input limits')
    if request.limits.memory_mb > 4096:
        raise SandboxProtocolError('container memory exceeds the fixed VM workload budget')


def extract_source(stream, root: Path, request: SandboxRequest) -> None:
    """Accept regular files in the exact protected order; never tar.extractall."""
    root.mkdir(mode=0o700)
    entries = iter(request.source_entries)
    count = 0
    with tarfile.open(fileobj=stream, mode='r|') as archive:
        for member in archive:
            expected = next(entries, None)
            if (expected is None or member.name != 'source/' + expected.path
                or not member.isfile() or member.size != expected.byte_length
                or member.pax_headers):
                raise SandboxProtocolError('archive differs from protected source manifest')
            target = root / expected.path
            if not target.resolve().is_relative_to(root.resolve()):
                raise SandboxProtocolError('source archive escapes its job')
            target.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
            with archive.extractfile(member) as incoming, target.open('xb') as outgoing:
                digest = hashlib.sha256()
                while chunk := incoming.read(65536):
                    if (root.parent / 'cancel').exists():
                        raise SandboxProtocolError('job canceled during source transfer')
                    outgoing.write(chunk)
                    digest.update(chunk)
            if digest.hexdigest() != expected.sha256:
                raise SandboxProtocolError('source archive file hash differs')
            target.chmod(0o555 if expected.mode == '100755' else 0o444)
            count += 1
    if next(entries, None) is not None or count != len(request.source_entries):
        raise SandboxProtocolError('source archive is incomplete')
    # Containers use a subuid, so all parent directories must allow traversal.
    root.chmod(0o755)


def verify_source(root: Path, request: SandboxRequest) -> None:
    actual = set()
    for target in root.rglob('*'):
        if target.is_symlink():
            raise SandboxProtocolError('source acquired a symbolic link')
        if target.is_file():
            actual.add(target.relative_to(root).as_posix())
    if actual != {entry.path for entry in request.source_entries}:
        raise SandboxProtocolError('source inventory changed')
    for entry in request.source_entries:
        target = root / entry.path
        with target.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        if target.stat().st_size != entry.byte_length or digest != entry.sha256:
            raise SandboxProtocolError('source bytes changed')


def run_check(request: SandboxRequest, identity: LinuxIdentity, index: int, root: Path,
              *, cold_start_samples: list[int] | None = None):
    check = request.checks[index]
    name = container_names(request)[index]
    if inspect_container(name) is not None:
        raise SandboxProtocolError('container name was not absent before creation')
    created = False
    process = None
    threads = []
    started = time.monotonic()
    status = None
    stdout, stderr = bytearray(), bytearray()
    stdout_overflow, stderr_overflow = [False], [False]
    try:
        if (root / 'cancel').exists():
            raise SandboxProtocolError('job canceled before container creation')
        # Cleanup must also inspect the name when create times out after the
        # daemon accepted it; ownership is validated before every remove.
        created = True
        create_started_at = datetime.now(UTC)
        docker(*create_argv(request, identity, check, index, str(root / 'source')))
        observed = inspect_container(name)
        require_owned(observed or {}, request, identity, name)
        process = subprocess.Popen(['/usr/bin/docker', 'start', '--attach', name],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env=docker_environment())
        threads = [threading.Thread(target=capture_bounded,
            args=(process.stdout, min(check.max_stdout_bytes, request.limits.max_result_bytes // 4), stdout, stdout_overflow), daemon=True),
            threading.Thread(target=capture_bounded,
            args=(process.stderr, min(check.max_stderr_bytes, request.limits.max_result_bytes // 4), stderr, stderr_overflow), daemon=True)]
        for thread in threads:
            thread.start()
        remaining = (request.expires_at - datetime.now(UTC)).total_seconds() - 30
        deadline = started + max(0, min(check.timeout_seconds, remaining))
        while process.poll() is None:
            if (root / 'cancel').exists():
                status = SandboxCommandStatus.INTERRUPTED
                break
            if time.monotonic() >= deadline:
                status = SandboxCommandStatus.TIMEOUT
                break
            time.sleep(.05)
        if status is not None:
            docker('container', 'kill', name)
        process.wait(timeout=15)
        for thread in threads:
            thread.join(timeout=5)
        if any(thread.is_alive() for thread in threads):
            raise SandboxProtocolError('container output failed to drain')
        observed = inspect_container(name)
        require_owned(observed or {}, request, identity, name)
        state = observed.get('State', {})
        if state.get('Running') is not False or type(state.get('ExitCode')) is not int:
            raise SandboxProtocolError('container termination is unproven')
        if cold_start_samples is not None:
            container_started = datetime.fromisoformat(state['StartedAt'])
            elapsed = (container_started - create_started_at).total_seconds()
            if not 0 <= elapsed <= request.limits.wall_time_seconds or container_started > datetime.now(UTC):
                raise SandboxProtocolError('Docker container startup timestamp is invalid')
            cold_start_samples.append(int(elapsed * 1000))
        if state.get('OOMKilled') or state.get('Error'):
            status = SandboxCommandStatus.ENVIRONMENT_ERROR
        if status is None:
            status = SandboxCommandStatus.PASS if state['ExitCode'] == 0 else SandboxCommandStatus.FAIL
        return SandboxCommandResult(command_id=check.command_id, status=status,
            exit_code=state['ExitCode'] if status in {SandboxCommandStatus.PASS, SandboxCommandStatus.FAIL} else None,
            duration_ms=int((time.monotonic() - started) * 1000),
            stdout_base64=base64.b64encode(stdout).decode(), stderr_base64=base64.b64encode(stderr).decode(),
            stdout_sha256=hashlib.sha256(stdout).hexdigest(), stderr_sha256=hashlib.sha256(stderr).hexdigest(),
            stdout_truncated=stdout_overflow[0], stderr_truncated=stderr_overflow[0])
    finally:
        try:
            if created:
                observed = inspect_container(name)
                if observed is not None:
                    require_owned(observed, request, identity, name)
                    docker('container', 'rm', '--force', name)
                if inspect_container(name) is not None:
                    raise SandboxProtocolError('check container cleanup is unproven')
        finally:
            if process is not None:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=15)
                for thread in threads:
                    thread.join(timeout=5)
                process.stdout.close()
                process.stderr.close()


def cleanup_source(root: Path) -> None:
    source = root / 'source'
    if source.exists():
        if root.is_symlink() or source.is_symlink() or root.parent != JOBS:
            raise SandboxProtocolError('refusing source cleanup outside the owned job')
        shutil.rmtree(source)


def stop_job(request: SandboxRequest, identity: LinuxIdentity) -> dict:
    import fcntl

    root = JOBS / str(request.run_id)
    if not root.exists():
        # A delayed run request cannot race after this tombstone is published.
        root.mkdir(mode=0o700)
        (root / 'request.json').write_bytes(canonical_json_bytes(request))
    if (root / 'request.json').read_bytes() != canonical_json_bytes(request):
        raise SandboxProtocolError('stop request differs from the owned job')
    (root / 'cancel').touch(exist_ok=True)
    deadline = time.monotonic() + 45
    with (root / 'lock').open('a+b') as lock:
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise SandboxProtocolError('job failed to acknowledge cancellation')
                time.sleep(.1)
        remove_owned(request, identity)
        cleanup_source(root)
    return {'stopped': True, 'request_hash': request.request_hash, 'vm_id': str(identity.vm_id)}


def wait_for_request_clock(request: SandboxRequest) -> None:
    """Keep strict timestamps despite small independent host/guest clock skew.

    Never change clocks or invent timestamps. A guest behind the host waits at
    most five seconds; larger skew fails closed. The host transport deadline
    remains authoritative for the request's total elapsed time.
    """
    deadline = time.monotonic() + 5
    while (ahead := (request.created_at - datetime.now(UTC)).total_seconds()) > 0:
        if ahead > 5 or time.monotonic() >= deadline:
            raise SandboxProtocolError('host and Linux executor clocks differ excessively')
        time.sleep(min(ahead, .1))


def read_metrics(request: SandboxRequest, identity: LinuxIdentity) -> dict:
    root = JOBS / str(request.run_id)
    if (root / 'request.json').read_bytes() != canonical_json_bytes(request):
        raise SandboxProtocolError('metrics request differs from the owned job')
    result = json.loads((root / 'metrics.json').read_bytes())
    if (set(result) != {'run_id', 'request_hash', 'vm_id', 'cold_start_ms'}
        or result['run_id'] != str(request.run_id) or result['request_hash'] != request.request_hash
        or result['vm_id'] != str(identity.vm_id) or type(result['cold_start_ms']) is not int
        or not 0 <= result['cold_start_ms'] <= request.limits.wall_time_seconds * 1000):
        raise SandboxProtocolError('metrics do not bind the completed request')
    return result


def run_job(request: SandboxRequest, identity: LinuxIdentity, stream):
    import fcntl

    if datetime.now(UTC) >= request.expires_at or os.getuid() != identity.rootless_uid:
        raise SandboxProtocolError('expired request or unexpected manager account')
    wait_for_request_clock(request)
    require_rootless_info(json.loads(docker('info', '--format', '{{json .}}')), identity)
    if os.cpu_count() != identity.vm_cpus:
        raise SandboxProtocolError('VM CPU allocation changed')
    image = json.loads(docker('image', 'inspect', identity.image_id))
    if len(image) != 1 or image[0].get('Id') != identity.image_id:
        raise SandboxProtocolError('pinned Linux image is unavailable')
    root = JOBS / str(request.run_id)
    root.mkdir(mode=0o700, exist_ok=False)
    (root / 'request.json').write_bytes(canonical_json_bytes(request))
    started = datetime.now(UTC)
    with (root / 'lock').open('xb') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            extract_source(stream, root / 'source', request)
            verify_source(root / 'source', request)
            commands = []
            cold_start_samples = []
            for index in range(len(request.checks)):
                commands.append(run_check(request, identity, index, root, cold_start_samples=cold_start_samples))
                if sum(len(canonical_json_bytes(item)) for item in commands) > request.limits.max_result_bytes - 4096:
                    raise SandboxProtocolError('captured commands exceed the result budget')
            verify_source(root / 'source', request)
            remove_owned(request, identity)
            result = build_sandbox_result(run_id=request.run_id, operation_id=request.operation_id,
                session_id=request.session_id, attempt_id=request.attempt_id, nonce=request.nonce,
                request_hash=request.request_hash, source_hash=request.source_hash,
                policy_hash=request.policy_hash, environment_hash=request.environment_hash,
                started_at=started, finished_at=datetime.now(UTC), commands=commands,
                source_unchanged=True, process_tree_stopped=True, error_class=None)
            data = canonical_json_bytes(result)
            if len(data) > request.limits.max_result_bytes:
                raise SandboxProtocolError('result exceeds the protected byte limit')
            (root / 'result.json').write_bytes(data)
            (root / 'metrics.json').write_text(json.dumps({'run_id': str(request.run_id),
                'request_hash': request.request_hash, 'vm_id': str(identity.vm_id),
                'cold_start_ms': sum(cold_start_samples)}), encoding='utf-8')
            return data
        finally:
            remove_owned(request, identity)
            cleanup_source(root)


def main() -> int:
    try:
        if sys.platform != 'linux':
            raise SandboxProtocolError('manager requires its dedicated Linux VM')
        identity = load_identity(IDENTITY)
        if hashlib.sha256(Path(__file__).read_bytes()).hexdigest() != identity.manager_sha256:
            raise SandboxProtocolError('installed manager source changed')
        raw = sys.stdin.buffer.readline(MAX_MAILBOX_BYTES + 1)
        if len(raw) > MAX_MAILBOX_BYTES or not raw.endswith(b'\n'):
            raise SandboxProtocolError('missing or oversized management header')
        header = json.loads(raw, object_pairs_hook=_reject_duplicate_pairs)
        if header == {'action': 'health'}:
            require_rootless_info(json.loads(docker('info', '--format', '{{json .}}')), identity)
            result = canonical_json_bytes(identity)
        else:
            if not isinstance(header, dict) or set(header) != {'action', 'request', 'policy'}:
                raise SandboxProtocolError('unknown management operation')
            request = SandboxRequest.model_validate_json(json.dumps(header['request']))
            policy = PythonProfile.model_validate_json(json.dumps(header['policy']))
            if request.policy_hash != policy.policy_hash or any(policy.get_check(check.command_id) != check for check in request.checks):
                raise SandboxProtocolError('request checks differ from protected policy')
            validate_request(request, identity)
            if header['action'] == 'run':
                def expired(_signum, _frame):
                    raise TimeoutError('Linux request wall deadline reached')
                signal.signal(signal.SIGALRM, expired)
                remaining = (request.expires_at - datetime.now(UTC)).total_seconds() - 30
                if remaining <= 0:
                    raise SandboxProtocolError('request has insufficient time for cleanup')
                signal.setitimer(signal.ITIMER_REAL, remaining)
                try:
                    result = run_job(request, identity, sys.stdin.buffer)
                finally:
                    signal.setitimer(signal.ITIMER_REAL, 0)
            elif header['action'] == 'stop':
                result = json.dumps(stop_job(request, identity)).encode()
            elif header['action'] == 'metrics':
                result = json.dumps(read_metrics(request, identity)).encode()
            else:
                raise SandboxProtocolError('unknown management action')
        sys.stdout.buffer.write(result)
        sys.stdout.buffer.flush()
        return 0
    except (OSError, ValueError, KeyError, TypeError, LocalForgeError, subprocess.SubprocessError, tarfile.TarError) as exc:
        # No raw subprocess output, project text, credentials, or traceback.
        sys.stderr.write(type(exc).__name__ + ': Linux executor failed closed\n')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
