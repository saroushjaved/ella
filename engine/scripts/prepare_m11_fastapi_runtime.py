"""Prepare a separate hash-pinned guest image; qualification remains a live gate.

Only prebuilt, hash-checked wheels are installed. Neither project code nor guest
tests execute on the host. Existing qualified M6 assets are never modified.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
from email.parser import Parser
from pathlib import Path

from build_m6_runtime import _inventory

from localforge.conductor.runtime import QUALIFIED_RUNTIME_HASH
from localforge.security import read_verified_regular_file
from localforge.tools.workspace import source_tree_hash


def main():
    workspace = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=workspace / 'build/m11-runtime-fastapi')
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(workspace / 'build'):
        raise ValueError('guest_image_output_must_stay_in_workspace_build')
    manifest_path = output.parent / (output.name + '-manifest.json')
    if output.exists() or manifest_path.exists():
        raise ValueError('guest_image_already_exists_choose_new_output')
    base = workspace / 'build/m6-runtime'
    data, _, base_manifest_sha256 = read_verified_regular_file(workspace / 'build/m6-runtime-manifest.json',
        trusted_root=workspace, max_bytes=8 * 1024 * 1024)
    manifest = json.loads(data)
    base_entries, _ = _inventory(base)
    if manifest['runtime_hash'] != QUALIFIED_RUNTIME_HASH or source_tree_hash(base_entries) != QUALIFIED_RUNTIME_HASH:
        raise ValueError('qualified_base_runtime_changed')
    lock = workspace / 'docs/benchmarks-fastapi.lock.txt'
    lock_data, _, lock_sha256 = read_verified_regular_file(lock, trusted_root=workspace, max_bytes=1024 * 1024)
    if not lock_data or b'--hash=sha256:' not in lock_data:
        raise ValueError('guest_dependency_lock_missing_hashes')
    shutil.copytree(base, output)
    copied, _ = _inventory(output)
    if copied != base_entries:
        raise ValueError('guest_base_copy_mismatch')
    site = output / 'python/Lib/site-packages'
    environment = dict(os.environ)
    environment['UV_CACHE_DIR'] = str(workspace / 'build/uv-cache')
    # Do not inherit alternate registries. This preparation uses public PyPI.
    for name in ('UV_INDEX', 'UV_INDEX_URL', 'UV_EXTRA_INDEX_URL', 'UV_DEFAULT_INDEX', 'UV_FIND_LINKS'):
        environment.pop(name, None)
    command = [str(workspace / '.tools/uv/bin/uv.exe'), '--no-config', 'pip', 'install',
        '--python', str(workspace / '.venv/Scripts/python.exe'), '--target', str(site),
        '--link-mode', 'copy', '--only-binary', ':all:', '--require-hashes', '--no-deps',
        '--default-index', 'https://pypi.org/simple', '--requirement', str(lock)]
    subprocess.run(command, cwd=workspace, env=environment, check=True, timeout=300)
    packages = {}
    for path in sorted(site.glob('*.dist-info/METADATA')):
        metadata = Parser().parsestr(path.read_text(encoding='utf-8'))
        name, version = metadata['Name'], metadata['Version']
        if not name or not version or name in packages:
            raise ValueError('guest_distribution_metadata_invalid')
        packages[name] = version
    entries, total = _inventory(output)
    # Recheck the original after preparation; preserve its qualification.
    if _inventory(base)[0] != base_entries:
        raise ValueError('qualified_base_runtime_changed_during_preparation')
    document = {**manifest, 'qualification': 'pending', 'base_runtime_hash': QUALIFIED_RUNTIME_HASH,
        'base_manifest_sha256': base_manifest_sha256, 'dependency_lock_sha256': lock_sha256,
        'packages': packages, 'runtime_hash': source_tree_hash(entries), 'total_bytes': total,
        'file_count': len(entries), 'entries': [entry.model_dump(mode='json') for entry in entries]}
    encoded = json.dumps(document, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()
    with manifest_path.open('xb') as stream:
        stream.write(encoded)
    print(json.dumps({'runtime_root': str(output), 'manifest': str(manifest_path),
        'manifest_sha256': hashlib.sha256(encoded).hexdigest(), 'runtime_hash': document['runtime_hash'],
        'base_runtime_hash': QUALIFIED_RUNTIME_HASH, 'dependency_lock_sha256': lock_sha256,
        'packages': packages, 'files': len(entries), 'bytes': total, 'qualification': 'pending'}, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
