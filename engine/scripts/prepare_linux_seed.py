"""Prepare NoCloud data and pinned SSH keys without launching a VM."""

from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import json
import os
import subprocess
from pathlib import Path


def prepare(workspace: Path, wheel: Path) -> None:
    root = workspace / 'build/linux-vm'
    credentials, seed = root / 'credentials', root / 'seed'
    credentials.mkdir(exist_ok=True)
    seed.mkdir(exist_ok=True)
    principal = subprocess.run(['whoami.exe', '/user', '/fo', 'csv', '/nh'],
        check=True, capture_output=True, text=True, timeout=10)
    user_sid = next(csv.reader(principal.stdout.strip().splitlines()))[1]
    if not user_sid.startswith('S-1-5-'):
        raise ValueError('could not identify current Windows principal')

    def protect(path: Path, directory=False):
        rights = '(OI)(CI)F' if directory else 'F'
        subprocess.run(['icacls.exe', str(path), '/inheritance:r', '/grant:r',
            '*' + user_sid + ':' + rights, '*S-1-5-18:' + rights],
            check=True, capture_output=True, timeout=15)

    protect(credentials, directory=True)
    protect(seed, directory=True)
    keygen = Path(os.environ.get('SystemRoot', 'C:/Windows')) / 'System32/OpenSSH/ssh-keygen.exe'
    for name in ('admin', 'executor', 'ssh_host_ed25519_key'):
        path = credentials / name
        if not path.exists():
            subprocess.run([str(keygen), '-q', '-t', 'ed25519', '-N', '', '-C', 'localforge-vm',
                            '-f', str(path)], check=True, timeout=30)
        if not path.with_suffix('.pub').is_file():
            raise ValueError('partial SSH key pair; refusing to overwrite')
    public_host = (credentials / 'ssh_host_ed25519_key.pub').read_text().strip()
    (root / 'known_hosts').write_text('192.168.241.2 ' + public_host + '\n', encoding='ascii')
    files = []

    def add(path, data, permissions='0644', owner='root:root'):
        files.append({'path': path, 'owner': owner, 'permissions': permissions,
                      'encoding': 'b64', 'content': base64.b64encode(data).decode()})

    prefix = '/opt/localforge/bootstrap/'
    add(prefix + wheel.name, wheel.read_bytes())
    add(prefix + 'manager-requirements.txt', (workspace / 'docs/linux-manager.lock.txt').read_bytes())
    add(prefix + 'image/requirements.txt', (workspace / 'docs/benchmarks-linux.lock.txt').read_bytes())
    add(prefix + 'image/Dockerfile', (workspace / 'scripts/linux/Dockerfile').read_bytes())
    add(prefix + 'bootstrap.sh', (workspace / 'scripts/linux/bootstrap.sh').read_bytes(), '0700')
    # The Hyper-V helper fills this public VM identity only after New-VM.
    add(prefix + 'vm.json', b'{"vm_id":"__VM_ID__"}\n')
    # Avoid base64-encoding this one token: admin provisioning replaces it.
    files[-1] = {'path': prefix + 'vm.json', 'owner': 'root:root',
                 'permissions': '0644', 'content': '{"vm_id":"__VM_ID__"}\n'}
    add('/etc/ssh/sshd_config.d/00-localforge.conf', b'''ListenAddress 192.168.241.2
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
AllowUsers lfadmin lfexec
AllowTcpForwarding no
AllowAgentForwarding no
X11Forwarding no
PermitTunnel no
GatewayPorts no
''')
    executor_key = (credentials / 'executor.pub').read_text().strip()
    forced = ('from="192.168.241.1",restrict,command="/opt/localforge/venv/bin/python '
              '-m localforge.linux_executor.manager" ' + executor_key)
    config = {'hostname': 'localforge-executor', 'manage_etc_hosts': True,
        'disable_root': True, 'ssh_pwauth': False,
        'ssh_keys': {'ed25519_private': (credentials / 'ssh_host_ed25519_key').read_text(),
                     'ed25519_public': public_host},
        'users': [{'name': 'lfadmin', 'uid': 1000, 'groups': ['sudo'], 'shell': '/bin/bash',
                   'lock_passwd': True, 'sudo': ['ALL=(ALL) NOPASSWD:ALL'],
                   'ssh_authorized_keys': [(credentials / 'admin.pub').read_text().strip()]},
                  {'name': 'lfexec', 'uid': 1001, 'shell': '/bin/bash', 'lock_passwd': True,
                   'ssh_authorized_keys': [forced]}],
        'package_update': True,
        'packages': ['openssh-server', 'python3-venv', 'uidmap', 'dbus-user-session',
                     'slirp4netns', 'ca-certificates', 'curl', 'gnupg'],
        'write_files': files,
        'runcmd': [['bash', prefix + 'bootstrap.sh']],
        'final_message': 'LocalForge initial VM setup finished; check bootstrap and qualification evidence.'}
    network = {'version': 2, 'ethernets': {
        'management': {'match': {'macaddress': '00:15:5d:7a:24:02'}, 'set-name': 'lfmgmt',
                       'addresses': ['192.168.241.2/30'], 'dhcp4': False, 'dhcp6': False},
        'provisioning': {'match': {'macaddress': '00:15:5d:7a:24:03'}, 'set-name': 'lfsetup',
                         'dhcp4': True, 'dhcp6': False}}}
    (seed / 'user-data.template').write_text('#cloud-config\n' + json.dumps(config, indent=2) + '\n', encoding='utf-8')
    (seed / 'meta-data').write_text('instance-id: localforge-linux-v1\nlocal-hostname: localforge-executor\n', encoding='utf-8')
    (seed / 'network-config').write_text(json.dumps(network, indent=2) + '\n', encoding='utf-8')
    for private_path in (*credentials.iterdir(), *seed.iterdir()):
        protect(private_path)
    # Do not expose private material in the preparation manifest or stdout.
    manifest = {'schema_version': 1, 'wheel_sha256': hashlib.sha256(wheel.read_bytes()).hexdigest(),
                'files': {str(path.relative_to(workspace)).replace('\\', '/'):
                          hashlib.sha256(path.read_bytes()).hexdigest() for path in
                          (seed / 'user-data.template', seed / 'meta-data', seed / 'network-config')}}
    (root / 'seed-manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--wheel', type=Path, required=True)
    args = parser.parse_args()
    prepare(Path(__file__).resolve().parents[1], args.wheel.resolve())
    print('NoCloud seed and pinned SSH keys prepared; no VM launched.')
