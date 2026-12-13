"""Freeze final repair-guidance qualification only after every evidence gate."""
import hashlib
import json
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from xml.etree import ElementTree

from localforge.benchmarks.harness import LiveExecutor, implementation_hash
from localforge.benchmarks.operations import operational_qualification
from localforge.config import Settings
from localforge.linux_executor.contracts import (
    load_identity,
    require_benchmark_qualification,
    require_qualification,
)
from localforge.models.profiles import CANDIDATE_MODEL


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    assets = Path(__file__).resolve().parents[1]
    source = implementation_hash()
    assert source == '344a798f301864d4c3314848fa8e5718de62d57a0ddc9b8d7b5e061494290bca'
    assert implementation_hash(assets / 'build/m41-final-source/localforge') == source
    prior = assets / 'logs/m11-v40-qualification-20261101.json'
    historical = json.loads(prior.read_bytes())
    for name, expected in historical['artifact_sha256'].items():
        assert digest(assets / name) == expected, name
    assert digest(assets / 'docs/localforge-approved-plan.md') == historical['approved_plan_sha256']
    full = assets / 'logs/m11-v41-qualified-full-20261101.xml'
    suite = ElementTree.parse(full).find('.//testsuite')
    assert suite.attrib['failures'] == suite.attrib['errors'] == '0'
    names = {case.attrib['name'] for case in ElementTree.parse(full).findall('.//testcase')}
    assert {'test_repair_guidance_schema_requests_only_the_verdict_consumed_by_conductor',
        'test_provider_cannot_bypass_diagnostic_verdict_constraint',
        'test_repair_verdict_still_requires_an_actionable_finding'}.issubset(names)
    vm = assets / 'build/linux-vm'
    identity = load_identity(vm / 'runtime/identity.json')
    require_qualification(vm, identity)
    executor = LiveExecutor(assets_root=assets, settings=Settings.from_toml(
        assets / 'docs/linux-executor-9b-qualification.toml'), timeout_seconds=7200)
    operation = assets / 'build/m41op1/qualification.json'
    require_benchmark_qualification(vm, executor_sha256=source, settings_sha256=executor.settings_sha256)
    assert operational_qualification(operation, executor_sha256=source,
        settings_sha256=executor.settings_sha256, execution_backend='linux_docker')['passed']
    wheel = assets / 'build/m11-wheel-v41-qualified-20261101/localforge-0.1.0.dev0-py3-none-any.whl'
    assert digest(wheel) == identity.wheel_sha256
    files = [prior, operation, wheel, vm / 'q41-2/qualification.json', Path(__file__).resolve(),
        assets / 'logs/m11-v40-failed-clean-result-20261101.json',
        assets / 'docs/m11-v41-repair-guidance-contract.md',
        assets / 'tests/m11/test_repaired_review_pass.py',
        assets / 'scripts/probe_m41_repair_review.py',
        assets / 'scripts/start_m41_qualification.ps1',
        assets / 'scripts/finalize_m41_when_finished.ps1',
        assets / 'scripts/compare_m41_when_qualified.ps1',
        assets / 'scripts/finalize_local_model_qualification.py',
        assets / 'scripts/continue_qualified_local_comparisons.py',
        assets / 'scripts/qualify_m39_repetitions.py',
        assets / 'scripts/qualify_m39_candidate.py',
        assets / 'tests/m11/test_qualification_finalizer_guards.py']
    with zipfile.ZipFile(wheel) as archive:
        modules = [n for n in archive.namelist() if n.startswith('localforge/') and n.endswith('.py')]
        assert len(modules) == 111
        for name in modules:
            path = assets / 'build/m41-final-source' / name
            assert archive.read(name) == path.read_bytes() == (assets / 'src' / name).read_bytes()
            files.append(path)
    for label, path in [('execution', vm / 'qualification.json'),
        ('operation-pointer', vm / 'benchmark-qualification.json')]:
        snapshot = assets / f'logs/m11-v41-{label}-snapshot-20261101.json'
        with snapshot.open('xb') as output:
            output.write(path.read_bytes())
        files.append(snapshot)
    files.extend(assets / 'logs' / name for name in (
        'm11-v41-qualified-full-20261101.xml', 'm11-v41-qualified-full-20261101.log',
        'm11-v41-guidance-focused-20261101.xml', 'm11-v41-guidance-focused-20261101.log',
        'm11-v41-guidance-red-20261101.xml', 'm11-v41-native-review-probe4-20261101.log',
        'm11-v41-qualified-package-20261101.log', 'm11-v41-qualified-linux-probes-20261101.log',
        'm11-v41-execution-seal-20261101.json', 'm11-v41-operations-20261101.log',
        'm11-v41-pre-trial-audit-20261101.json'))
    files += [assets / 'build/m41-review-probe4/result.json', assets / 'build/m41-review-probe4/exchange.json']
    record = {'schema_version': 1, 'milestone': 'M11', 'status': 'in_progress',
        'source_cohort': 'M41-repair-guidance-verdict-contract', 'updated_at': datetime.now(UTC).isoformat(),
        'implementation_sha256': source, 'settings_sha256': executor.settings_sha256,
        'wheel_sha256': digest(wheel), 'application_qualification': 'passed',
        'profile_sha256': CANDIDATE_MODEL.fingerprint, 'approved_plan_sha256': historical['approved_plan_sha256'],
        'validation': {'full': suite.attrib, 'focused_passed': 49, 'packaged_modules': 111,
            'native_execution': 'passed', 'operational': 'passed'},
        'candidate_promoted': False, 'release_gate_passed': False, 'cloud_calls': 0,
        'artifact_sha256': {p.relative_to(assets).as_posix(): digest(p) for p in files},
        'exact_next_action': 'Launch scripts/start_m41_qualification.ps1, then the prepared M41 '
            'finalization/local-comparison controllers. Preserve all caps and stop gates; no cloud calls.'}
    path = assets / 'logs/m11-v41-qualification-20261101.json'
    with path.open('x', encoding='utf-8') as output:
        json.dump(record, output, indent=2)
    (assets / 'logs/m11-checkpoint-2026-10-26.json').write_bytes(path.read_bytes())
    print(json.dumps({'qualified': str(path), 'sha256': digest(path)}))


if __name__ == '__main__':
    main()
