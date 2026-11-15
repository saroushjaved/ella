"""Verify Ubuntu's generic QCOW2 disk, then convert it to Hyper-V VHDX.

Only checksum-pinned vendor tooling executes; no VM or project code starts.
Canonical's rootfs tarball and Azure-specific VHD are not local Hyper-V disks.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

RELEASE = '20261017'
BASE_URL = f'https://cloud-images.ubuntu.com/releases/noble/release-{RELEASE}/'
IMAGE = 'ubuntu-24.04-server-cloudimg-amd64.img'
IMAGE_SHA256 = '04e8f2461a16a44e78a370284471f29616cdd9baf1893df25807b71f985b6c94'
SIGNER = 'D2EB44626FDDC30B513D5BB71A5D6C4C7DB87C81'
QEMU_INSTALLER = 'qemu-w64-setup-20260811.exe'
QEMU_SHA512 = ('5bcf9eed634e8575a37b74f445af41a2fe4106da512d0c30c368301d4c105037f'
               'dfab40a5287367a28a957624cddebbc8c07e16c88ab6634f554cdf3d16bf543')


def file_hash(path: Path, algorithm='sha256') -> str:
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()


def prepare(workspace: Path) -> dict:
    output = workspace / 'build/linux-vm'
    downloads = output / 'downloads'
    image = downloads / IMAGE
    gpg = Path('C:/Program Files/Git/usr/bin/gpg.exe')
    relative = downloads.relative_to(workspace).as_posix()
    verified = subprocess.run([str(gpg), '--batch', '--homedir', relative + '/gnupg',
        '--status-fd', '1', '--verify', relative + '/SHA256SUMS.gpg',
        relative + '/SHA256SUMS'], cwd=workspace, capture_output=True, check=False, timeout=30)
    (downloads / 'signature-verification.txt').write_bytes(verified.stdout + verified.stderr)
    verified.check_returncode()
    if f'[GNUPG:] VALIDSIG {SIGNER} '.encode() not in verified.stdout:
        raise ValueError('Ubuntu signature does not have the pinned fingerprint')
    signed_lines = (downloads / 'SHA256SUMS').read_text(encoding='ascii').splitlines()
    if f'{IMAGE_SHA256} *{IMAGE}' not in signed_lines or file_hash(image) != IMAGE_SHA256:
        raise ValueError('Ubuntu boot disk does not match the signed checksum')
    installer = downloads / QEMU_INSTALLER
    if file_hash(installer, 'sha512') != QEMU_SHA512:
        raise ValueError('QEMU distribution differs from the vendor checksum')
    destination = output / 'ubuntu-base.vhdx'
    if destination.exists():
        raise ValueError('base disk exists; retained artifacts are never overwritten')
    tools = output / 'qemu-tools'
    if tools.exists():
        raise ValueError('converter directory exists; inspect retained artifacts before reuse')
    subprocess.run(['C:/Program Files/7-Zip/7z.exe', 'x', str(installer), '-o' + str(tools),
        'qemu-img.exe', '*.dll', '-r', '-y'], check=True, capture_output=True, timeout=120)
    converter = tools / 'qemu-img.exe'
    tool_inventory = {path.relative_to(tools).as_posix(): file_hash(path)
                      for path in tools.rglob('*') if path.is_file()}
    version = subprocess.run([str(converter), '--version'], check=True, capture_output=True, timeout=15)
    info = subprocess.run([str(converter), 'info', '--output=json', '-f', 'qcow2', str(image)],
                          check=True, capture_output=True, timeout=30)
    disk = json.loads(info.stdout)
    if disk.get('format') != 'qcow2' or disk.get('backing-filename') or disk['virtual-size'] > 64 * 1024**3:
        raise ValueError('unexpected generic disk format or backing file')
    checked = subprocess.run([str(converter), 'check', '-f', 'qcow2', str(image)],
                             check=True, capture_output=True, timeout=300)
    subprocess.run([str(converter), 'convert', '-f', 'qcow2', '-O', 'vhdx',
        '-o', 'subformat=dynamic', str(image), str(destination)], check=True, capture_output=True, timeout=600)
    compared = subprocess.run([str(converter), 'compare', '-f', 'qcow2', '-F', 'vhdx',
        str(image), str(destination)], check=True, capture_output=True, timeout=300)
    # QEMU marks its output NTFS-sparse. Hyper-V rejects that filesystem
    # attribute even though the VHDX itself correctly uses dynamic allocation.
    subprocess.run(['fsutil.exe', 'sparse', 'setflag', str(destination), '0'],
                   check=True, capture_output=True, timeout=300)
    record = {'schema_version': 1, 'created_at': datetime.now(UTC).isoformat(),
              'release': RELEASE, 'url': BASE_URL + IMAGE, 'signer_fingerprint': SIGNER,
              'image_sha256': IMAGE_SHA256, 'base_disk_sha256': file_hash(destination),
              'vhdx_bytes': destination.stat().st_size, 'virtual_bytes': disk['virtual-size'],
              'qemu_installer_sha512': QEMU_SHA512, 'tool_inventory_sha256': tool_inventory,
              'qemu_version': version.stdout.decode().splitlines()[0],
              'source_check': checked.stdout.decode(), 'virtual_disk_comparison': compared.stdout.decode(),
              'status': 'verified_disk_prepared', 'vm_created': False}
    (output / 'image-provenance.json').write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
    return record


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    print(json.dumps(prepare(Path(__file__).resolve().parents[1]), indent=2))
