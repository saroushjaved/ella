"""Collect trusted provisioning evidence over a pre-pinned administrator key."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import time
from pathlib import Path
from uuid import UUID

from localforge.linux_executor import manager
from localforge.linux_executor.contracts import LinuxConnection, LinuxIdentity
from localforge.linux_executor.transport import ssh_argv
from localforge.serialization import canonical_json_bytes


def digest(path: Path) -> str:
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def prepare_ssh(root: Path) -> Path:
    # Windows servicing hardlinks System32 files into WinSxS. Keep the strict
    # runtime no-hardlink policy by copying the existing OS client into a
    # dedicated directory and verifying that its bytes are identical.
    system = Path('C:/Windows/System32/OpenSSH/ssh.exe')
    executable = root / 'ssh-client/ssh.exe'
    executable.parent.mkdir(exist_ok=True)
    expected = digest(system)
    if not executable.exists():
        with system.open('rb') as source, executable.open('xb') as target:
            shutil.copyfileobj(source, target)
    if digest(executable) != expected or executable.stat().st_nlink != 1:
        raise ValueError('prepared SSH client differs from the installed OS client')
    return executable


def collect(workspace: Path, vm_id: UUID, timeout_seconds: int = 1800):
    root = workspace / 'build/linux-vm'
    executable = prepare_ssh(root)
    connection = LinuxConnection(ssh_path=str(executable), ssh_sha256=digest(executable),
        identity_file=str(root / 'credentials/admin'), known_hosts_file=str(root / 'known_hosts'),
        known_hosts_sha256=digest(root / 'known_hosts'))
    argv = ssh_argv(connection)[:-1] + ['lfadmin@' + connection.host]

    def remote(command: str, *, check=True):
        return subprocess.run([*argv, command], stdin=subprocess.DEVNULL,
            capture_output=True, timeout=25, check=check,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))

    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            observed = remote('sudo -n test -f /etc/localforge/provisioned', check=False)
        except subprocess.TimeoutExpired:
            # SSH can time out while the first boot is configuring its network.
            time.sleep(5)
            continue
        if observed.returncode == 0:
            break
        time.sleep(5)
    else:
        raise TimeoutError('VM provisioning not complete; inspect cloud-init and bootstrap logs')
    data = remote('cat /etc/localforge/identity.json').stdout
    identity = LinuxIdentity.model_validate_json(data)
    prepared = json.loads((root / 'seed-manifest.json').read_bytes())
    if (identity.vm_id != vm_id or identity.wheel_sha256 != prepared['wheel_sha256']
        or identity.manager_sha256 != digest(Path(manager.__file__))):
        raise ValueError('guest installation differs from the prepared source/package/VM')
    destination = root / 'runtime'
    destination.mkdir(exist_ok=False)
    (destination / 'identity.json').write_bytes(canonical_json_bytes(identity))
    # Only the constrained forced-command credential enters runtime configuration.
    connection = connection.model_copy(update={'identity_file': str(root / 'credentials/executor')})
    (root / 'connection.json').write_bytes(canonical_json_bytes(connection))
    evidence = root / 'guest-provisioning'
    evidence.mkdir(exist_ok=False)
    for name in ('docker-info.json', 'image-inspect.json', 'base-image-inspect.json', 'packages.tsv', 'base-image.txt'):
        artifact = remote('cat /etc/localforge/' + name).stdout
        if len(artifact) > 16 * 1024**2:
            raise ValueError('provisioning evidence exceeds bounds')
        (evidence / name).write_bytes(artifact)
    print(json.dumps({'status': 'guest_provisioned_unqualified', 'vm_id': str(vm_id),
                      'image_id': identity.image_id, 'docker_version': identity.docker_version}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--vm-id', type=UUID, required=True)
    args = parser.parse_args()
    collect(Path(__file__).resolve().parents[1], args.vm_id)
