"""Seal fresh M46 application evidence without asserting live model success."""
from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from xml.etree import ElementTree

from localforge.benchmarks.harness import LiveExecutor, implementation_hash
from localforge.benchmarks.operations import operational_qualification
from localforge.config import Settings
from localforge.linux_executor.contracts import load_identity, require_qualification, require_benchmark_qualification
from localforge.models.profiles import CANDIDATE_MODEL


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    root = Path(__file__).resolve().parents[1]
    prefix = 'm11-v46-fresh-20261104-approved'
    source = implementation_hash()
    assert source == 'fc1e3d62c727e2d375abacdbc9ed530db7be8aad3d3cc192660ddab349cda851'
    snapshot = root / 'build/m46-source-20261104-approved'
    assert implementation_hash(snapshot / 'localforge') == source
    settings = Settings.from_toml(root / 'docs/linux-executor-9b-qualification.toml')
    executor = LiveExecutor(assets_root=root, settings=settings, timeout_seconds=7200)
    vm = root / 'build/linux-vm'
    identity = load_identity(vm / 'runtime/identity.json')
    require_qualification(vm, identity)
    require_benchmark_qualification(vm, executor_sha256=source, settings_sha256=executor.settings_sha256)
    operation = root / 'build/m46op-20261104-approved/qualification.json'
    assert operational_qualification(operation, executor_sha256=source,
        settings_sha256=executor.settings_sha256, execution_backend='linux_docker')['passed']
    wheel = root / 'build/m11-wheel-m46-20261104-approved/localforge-0.1.0.dev0-py3-none-any.whl'
    assert digest(wheel) == identity.wheel_sha256
    xml = root / 'logs' / f'{prefix}-full.xml'
    suite = ElementTree.parse(xml).find('.//testsuite')
    assert suite.attrib['errors'] == suite.attrib['failures'] == '0'
    assert suite.attrib['tests'] == '1250' and suite.attrib['skipped'] == '1'
    files = [xml, wheel, operation, Path(__file__).resolve(),
        root / 'docs/linux-executor-9b-qualification.toml',
        root / 'docs/localforge-approved-plan.md', root / 'docs/localforge-linux-execution-amendment.md',
        root / 'scripts/qualify_m46.py', root / 'scripts/inspect_m11_wheel_m46.py',
        root / 'scripts/qualify_m39_repetitions.py', root / 'scripts/qualify_m39_candidate.py',
        root / 'logs/m11-v46-validation-20261102.json', root / 'logs/m11-v46-vm-resume-20261104.json',
        vm / 'q46-20261104-approved/qualification.json']
    files.extend(p for p in snapshot.rglob('*') if p.is_file())
    files.extend(root / 'logs' / f'{prefix}-{stage}.log' for stage in (
        'full', 'wheel', 'package', 'install', 'probes', 'seal', 'operations', 'pre-trial-audit'))
    for label, path in [('execution', vm / 'qualification.json'),
        ('operation-pointer', vm / 'benchmark-qualification.json'), ('identity', vm / 'runtime/identity.json')]:
        target = root / 'logs' / f'{prefix}-{label}-snapshot.json'
        with target.open('xb') as output:
            output.write(path.read_bytes())
        files.append(target)
    checkpoint = root / 'logs/m11-checkpoint-2026-10-26.json'
    previous = root / 'logs/m11-checkpoint-before-m46-20261104.json'
    with previous.open('xb') as output:
        output.write(checkpoint.read_bytes())
    files.append(previous)
    record = dict(status='in_progress', milestone='M11', updated_at=datetime.now(UTC).isoformat(),
        source_cohort='M46-fresh-20261104', implementation_sha256=source,
        settings_sha256=executor.settings_sha256, profile_sha256=CANDIDATE_MODEL.fingerprint,
        wheel_sha256=identity.wheel_sha256, full_regression=suite.attrib,
        application_qualification='passed', operational='passed', packaged_modules=111,
        live_model_success='unverified', model_promoted=False, release_gate_passed=False,
        cloud_calls=0, authorized_live_root='build/m46candidate-20261104-approved',
        artifact_sha256={p.relative_to(root).as_posix(): digest(p) for p in files})
    path = root / 'logs/m11-v46-qualification-20261104.json'
    with path.open('x', encoding='utf-8') as output:
        json.dump(record, output, indent=2)
        output.write('\n')
    checkpoint.write_bytes(path.read_bytes())
    print(json.dumps(dict(application_qualified=str(path), sha256=digest(path), live_model_success='unverified')))


if __name__ == '__main__':
    main()
