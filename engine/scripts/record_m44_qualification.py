"""Record exact application evidence for current-source finish admission."""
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
    root = Path(__file__).resolve().parents[1]
    source = implementation_hash()
    assert source == '4efd2170bc9929856d93f955154e249a983326200fd2526a3e224968683e382a'
    assert implementation_hash(root / 'build/m44-source/localforge') == source
    prior = root / 'logs/m11-v43-qualification-20261101.json'
    old = json.loads(prior.read_bytes())
    for name, expected in old['artifact_sha256'].items():
        assert digest(root / name) == expected, name
    full = root / 'logs/m11-v44-full-20261101.xml'
    suite = ElementTree.parse(full).find('.//testsuite')
    assert suite.attrib['failures'] == suite.attrib['errors'] == '0'
    focused = ElementTree.parse(root / 'logs/m11-v44-focused-20261101.xml').find('.//testsuite')
    assert focused.attrib['failures'] == focused.attrib['errors'] == '0'
    assert focused.attrib['tests'] == '41'
    assert 'test_failed_finish_check_cannot_be_bypassed_by_completion_claim' in {
        case.attrib['name'] for case in ElementTree.parse(full).findall('.//testcase')}
    vm = root / 'build/linux-vm'
    identity = load_identity(vm / 'runtime/identity.json')
    require_qualification(vm, identity)
    executor = LiveExecutor(assets_root=root, settings=Settings.from_toml(
        root / 'docs/linux-executor-9b-qualification.toml'), timeout_seconds=7200)
    require_benchmark_qualification(vm, executor_sha256=source, settings_sha256=executor.settings_sha256)
    operation = root / 'build/m44op1/qualification.json'
    assert operational_qualification(operation, executor_sha256=source,
        settings_sha256=executor.settings_sha256, execution_backend='linux_docker')['passed']
    wheel = root / 'build/m11-wheel-m44-qualified-20261101/localforge-0.1.0.dev0-py3-none-any.whl'
    assert digest(wheel) == identity.wheel_sha256
    files = [prior, operation, wheel, vm / 'q44-1/qualification.json', Path(__file__).resolve(),
        root / 'logs/m11-v43-failed-clean-diagnosis-20261101.json',
        root / 'logs/m11-v43-failed-clean-result-20261101.json',
        root / 'docs/m11-v43-expense-outcome.md',
        root / 'logs/m11-v43-failed-clean-state-20261101.sqlite3',
        root / 'scripts/inspect_m11_wheel_m43.py',
        root / 'tests/m11/test_worker_tool_guide.py',
        root / 'tests/m11/test_noop_patch.py',
        root / 'docs/m11-v44-finish-admission.md',
        root / 'tests/m11/test_finish_admission.py', root / 'tests/m5/test_worker.py',
        *[root / 'scripts' / name for name in ('start_m44_qualification.ps1',
            'finalize_m44_trials.ps1', 'compare_m44_local.ps1',
            'finalize_local_model_qualification.py', 'continue_qualified_local_comparisons.py')]]
    with zipfile.ZipFile(wheel) as archive:
        modules = [name for name in archive.namelist() if name.startswith('localforge/') and name.endswith('.py')]
        assert len(modules) == 111
        for name in modules:
            path = root / 'build/m44-source' / name
            assert archive.read(name) == path.read_bytes() == (root / 'src' / name).read_bytes()
            files.append(path)
    for label, path in [('execution', vm / 'qualification.json'),
        ('operation-pointer', vm / 'benchmark-qualification.json')]:
        snapshot = root / f'logs/m11-v44-{label}-snapshot-20261101.json'
        with snapshot.open('xb') as output:
            output.write(path.read_bytes())
        files.append(snapshot)
    files.extend(root / 'logs' / name for name in (
        'm11-v44-full-20261101.xml', 'm11-v44-full-20261101.log',
        'm11-v44-focused-20261101.xml', 'm11-v44-focused-20261101.log',
        'm11-v44-package-20261101.log', 'm11-v44-linux-probes-20261101.log',
        'm11-v44-execution-seal-20261101.json', 'm11-v44-operations-20261101.log',
        'm11-v44-pre-trial-audit-20261101.json',
        'm11-v43-final-audit-20261101.json'))
    record = {'status': 'in_progress', 'milestone': 'M11', 'source_cohort': 'M44-current-source-finish-admission',
        'updated_at': datetime.now(UTC).isoformat(), 'implementation_sha256': source,
        'settings_sha256': executor.settings_sha256, 'profile_sha256': CANDIDATE_MODEL.fingerprint,
        'approved_plan_sha256': old['approved_plan_sha256'], 'wheel_sha256': identity.wheel_sha256,
        'application_qualification': 'passed', 'full_regression': suite.attrib, 'focused_passed': 41,
        'packaged_modules': 111, 'operational': 'passed', 'model_promoted': False,
        'release_gate_passed': False, 'cloud_calls': 0,
        'artifact_sha256': {p.relative_to(root).as_posix(): digest(p) for p in files},
        'exact_next_action': 'Launch the guarded M44 local pipeline and actively inspect its real '
            'project outcome. No scope/output/attempt increases and no cloud calls.'}
    path = root / 'logs/m11-v44-qualification-20261101.json'
    with path.open('x', encoding='utf-8') as output:
        json.dump(record, output, indent=2)
    (root / 'logs/m11-checkpoint-2026-10-26.json').write_bytes(path.read_bytes())
    print(json.dumps({'qualified': str(path), 'sha256': digest(path)}))


if __name__ == '__main__':
    main()
