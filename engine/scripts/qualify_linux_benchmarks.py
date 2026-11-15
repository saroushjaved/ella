"""Seal Linux benchmark prerequisites and lifecycle evidence at source/settings pins.

Requires a freshly qualified Linux executor and full raw probes from that same
cohort. Never creates an inference provider, runs benchmark tasks or calls cloud.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from localforge.benchmarks.catalog import load_project
from localforge.benchmarks.harness import LiveExecutor, implementation_hash
from localforge.benchmarks.operations import operational_qualification
from localforge.benchmarks.preflight import verify_native_prerequisite
from localforge.config import Settings
from localforge.linux_executor.contracts import (
    load_identity,
    require_benchmark_qualification,
    require_qualification,
)
from localforge.security import read_verified_regular_file
from localforge.serialization import canonical_json_bytes


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


async def run(args):
    assets, root = args.assets_root.resolve(), args.root.resolve()
    vm = assets / 'build/linux-vm'
    probe = args.probe_root.resolve()
    if not probe.is_relative_to(vm):
        raise ValueError('probe root must be within the owned VM assets')
    root.mkdir(parents=True, exist_ok=False)
    identity = load_identity(vm / 'runtime/identity.json')
    require_qualification(vm, identity)
    settings = Settings.from_toml(args.config)
    if settings.sandbox.backend != 'linux_docker':
        raise ValueError('Linux settings required')
    executor = LiveExecutor(assets_root=assets, settings=settings, timeout_seconds=args.timeout_seconds)
    source = implementation_hash()
    (root / 'identity.json').write_bytes(canonical_json_bytes(identity))
    qualification = json.loads((vm / 'qualification.json').read_bytes())
    for name, expected in qualification['artifact_sha256'].items():
        data, _, _ = read_verified_regular_file(vm / name, trusted_root=vm,
            max_bytes=8 * 1024**2, expected_sha256=expected)
        destination = root / 'execution' / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open('xb') as output:
            output.write(data)
    (root / 'execution/qualification.json').write_bytes((vm / 'qualification.json').read_bytes())
    prefix = 'execution/' + probe.relative_to(vm).as_posix()
    lifecycle = []
    for case in ('cancellation', 'recovery'):
        candidates = list((root / prefix / case / 'sandbox-runs').glob('*/ownership.json'))
        if len(candidates) != 1:
            raise ValueError('missing or ambiguous qualified lifecycle run')
        owner = candidates[0]
        lifecycle.append({'case': case, 'ownership': owner.relative_to(root).as_posix(),
            'request': (owner.parent / 'input/request.json').relative_to(root).as_posix(),
            'observation': prefix + '/' + case + '-result.json'})
    prerequisites = []
    for index, name in enumerate(('expense_cli', 'url_shortener', 'job_service')):
        directory = root / f'p{index}'
        result = await verify_native_prerequisite(shared=executor.shared, spec=load_project(name),
            directory=directory, executor_sha256=source, settings_sha256=executor.settings_sha256)
        candidates = list(result.parent.glob('sandbox-runs/*/ownership.json'))
        if len(candidates) != 1:
            raise ValueError('ambiguous native prerequisite run')
        run = candidates[0].parent
        prerequisites.append({'benchmark': name, 'result': result.relative_to(root).as_posix(),
            'request': (run / 'input/request.json').relative_to(root).as_posix(),
            'mailbox': (run / 'output/result.json').relative_to(root).as_posix(),
            'metrics': (run / 'output/metrics.json').relative_to(root).as_posix(),
            'ownership': (run / 'ownership.json').relative_to(root).as_posix()})
        print('PASS fixed Linux prerequisite: ' + name, flush=True)
    command = [sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider',
        'tests/m10/test_control.py', 'tests/m10/test_recovery.py', 'tests/m11/test_linux_benchmarks.py',
        '--basetemp', str(root / 'tests'), '--junitxml', str(root / 'regression.xml')]
    with (root / 'regression.log').open('wb') as log:
        result = await asyncio.to_thread(subprocess.run, command, cwd=assets,
            stdout=log, stderr=subprocess.STDOUT, timeout=600, check=False)
    if result.returncode or implementation_hash() != source:
        raise RuntimeError('operational regression failed or implementation changed')
    names = {'identity.json', 'execution/qualification.json', 'regression.xml'}
    names.update('execution/' + name for name in qualification['artifact_sha256'])
    names.update(item[key] for item in prerequisites for key in ('result', 'request', 'mailbox', 'metrics', 'ownership'))
    names.update(item[key] for item in lifecycle for key in ('observation', 'request', 'ownership'))
    record = {'schema_version': 2, 'execution': 'linux_docker', 'executor_sha256': source,
        'settings_sha256': executor.settings_sha256, 'identity': 'identity.json',
        'identity_sha256': hashlib.sha256(canonical_json_bytes(identity)).hexdigest(),
        'regression_xml': 'regression.xml', 'prerequisites': prerequisites, 'lifecycle': lifecycle,
        'artifact_sha256': {name: digest(root / name) for name in sorted(names)},
        'created_at': datetime.now(UTC).isoformat(), 'model_calls': 0, 'cloud_calls': 0}
    path = root / 'qualification.json'
    path.write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
    result = operational_qualification(path, executor_sha256=source,
        settings_sha256=executor.settings_sha256, execution_backend='linux_docker')
    if not result['passed']:
        raise RuntimeError('Linux operational evidence failed independent validation')
    pointer_path = vm / 'benchmark-qualification.json'
    if pointer_path.exists():
        (vm / ('benchmark-qualification-before-' + digest(pointer_path) + '.json')).write_bytes(pointer_path.read_bytes())
    pointer_path.write_text(json.dumps({'path': str(path), 'sha256': digest(path),
        'identity_sha256': record['identity_sha256']}, indent=2) + '\n', encoding='utf-8')
    require_benchmark_qualification(vm, executor_sha256=source, settings_sha256=executor.settings_sha256)
    print(json.dumps(result), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--probe-root', type=Path, required=True)
    parser.add_argument('--assets-root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--config', type=Path, default=Path('docs/linux-executor.toml'))
    parser.add_argument('--timeout-seconds', type=int, default=7200)
    args = parser.parse_args()
    try:
        asyncio.run(run(args))
    except Exception as exc:
        if args.root.is_dir():
            (args.root / 'failure.json').write_text(json.dumps({'error_type': type(exc).__name__,
                'error': str(exc)}, indent=2) + '\n', encoding='utf-8')
        raise
