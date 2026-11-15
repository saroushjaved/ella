"""Fixed Docker argv and ownership fences; no worker-provided shell commands."""

from __future__ import annotations

from pathlib import PurePosixPath

from localforge.errors import SandboxProtocolError
from localforge.linux_executor.contracts import LinuxIdentity
from localforge.profiles import TrustedCheck
from localforge.sandbox.protocol import SandboxRequest

LABEL_PREFIX = 'io.localforge.'


def container_names(request: SandboxRequest) -> tuple[str, ...]:
    return tuple(f'lf-{request.run_id.hex}-{index}' for index in range(len(request.checks)))


def ownership_labels(request: SandboxRequest, identity: LinuxIdentity) -> dict[str, str]:
    return {LABEL_PREFIX + key: str(value) for key, value in {
        'run': request.run_id, 'session': request.session_id, 'attempt': request.attempt_id,
        'operation': request.operation_id, 'request': request.request_hash,
        'vm': identity.vm_id, 'backend': identity.backend,
    }.items()}


def require_owned(observed: dict, request: SandboxRequest, identity: LinuxIdentity, name: str) -> None:
    if (name not in container_names(request) or observed.get('Name') != '/' + name
        or observed.get('Image') != identity.image_id
        or any(observed.get('Config', {}).get('Labels', {}).get(key) != value
               for key, value in ownership_labels(request, identity).items())):
        raise SandboxProtocolError('refusing to control a container with mismatched ownership')


def create_argv(request: SandboxRequest, identity: LinuxIdentity, check: TrustedCheck,
                index: int, source: str) -> list[str]:
    if index < 0 or index >= len(request.checks) or request.checks[index] != check:
        raise SandboxProtocolError('check does not bind the requested sequence')
    expected = f'/var/lib/localforge/jobs/{request.run_id}/source'
    if source != expected or str(PurePosixPath(source)) != source:
        raise SandboxProtocolError('container source mount is outside its owned job')
    # Windows CPU-rate percentage meant a fraction of the guest's total CPU
    # capacity. Four VM CPUs at 50% therefore maps to two Docker CPU units.
    cpus = identity.vm_cpus * request.limits.cpu_rate_percent / 100
    tmp_mb = min(512, max(64, request.limits.memory_mb // 4))
    working_directory = '/source' + ('' if check.working_directory == '.' else '/' + check.working_directory)
    argv = ['create', '--name', container_names(request)[index], '--pull=never',
        '--network=none', '--read-only', '--user=65532:65532', '--cap-drop=ALL',
        '--security-opt=no-new-privileges=true', '--init', '--stop-timeout=1',
        f'--memory={request.limits.memory_mb}m', f'--memory-swap={request.limits.memory_mb}m',
        f'--cpus={cpus:.2f}', f'--pids-limit={request.limits.max_processes}',
        '--ulimit=nofile=256:256', '--ulimit=core=0:0', '--log-driver=none',
        f'--tmpfs=/tmp:rw,nosuid,nodev,noexec,size={tmp_mb}m,mode=1777',
        f'--mount=type=bind,src={source},dst=/source,readonly',
        '--workdir=' + working_directory, '--hostname=localforge-check',
        '--env=HOME=/tmp', '--env=TMPDIR=/tmp', '--env=PYTHONHASHSEED=0',
        '--env=PYTHONUTF8=1', '--env=PYTHONPYCACHEPREFIX=/tmp/pycache',
        '--env=PYTHONPATH=/source/src:/source', '--env=PYTEST_DISABLE_PLUGIN_AUTOLOAD=1',
        '--env=RUFF_CACHE_DIR=/tmp/ruff', '--env=PYTEST_ADDOPTS=-p no:cacheprovider']
    for key, value in sorted(ownership_labels(request, identity).items()):
        argv.extend(['--label', key + '=' + value])
    executable = '/opt/venv/bin/python' if check.executable == 'python' else '/opt/venv/bin/ruff'
    return [*argv, '--entrypoint=' + executable, identity.image_id, *check.argv]


def require_rootless_info(info: dict, identity: LinuxIdentity) -> None:
    if (info.get('CgroupVersion') != '2' or info.get('CgroupDriver') != 'systemd'
        or info.get('NCPU') != identity.vm_cpus
        or info.get('ServerVersion') != identity.docker_version
        or not any(item.startswith('name=rootless') for item in info.get('SecurityOptions', []))
        or not any(item.startswith('name=seccomp,profile=builtin') for item in info.get('SecurityOptions', []))
        or info.get('Warnings')):
        raise SandboxProtocolError('Docker rootless, seccomp or cgroup limits are unavailable')
