"""Record exact application evidence for general caller-local repair guidance."""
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
    assert source == 'fa1c2352382560ecd04f1f6231c4902e137b56348375b8cf27eae19ba23ec1ed'
    assert implementation_hash(root / 'build/m43-final2-source/localforge') == source
    prior = root / 'logs/m11-v42-qualification-20261101.json'
    old = json.loads(prior.read_bytes())
    for name, expected in old['artifact_sha256'].items():
        assert digest(root / name) == expected, name
    full = root / 'logs/m11-v43-full-final-20261101.xml'
    suite = ElementTree.parse(full).find('.//testsuite')
    assert suite.attrib['failures'] == suite.attrib['errors'] == '0'
    focused = ElementTree.parse(root / 'logs/m11-v43-focused-final-20261101.xml').find('.//testsuite')
    assert focused.attrib['failures'] == focused.attrib['errors'] == '0'
    assert focused.attrib['tests'] == '59'
    assert 'test_truncated_response_preserves_accepted_work_and_uses_existing_retry' in {
        case.attrib['name'] for case in ElementTree.parse(full).findall('.//testcase')}
    vm = root / 'build/linux-vm'
    identity = load_identity(vm / 'runtime/identity.json')
    require_qualification(vm, identity)
    executor = LiveExecutor(assets_root=root, settings=Settings.from_toml(
        root / 'docs/linux-executor-9b-qualification.toml'), timeout_seconds=7200)
    require_benchmark_qualification(vm, executor_sha256=source, settings_sha256=executor.settings_sha256)
    operation = root / 'build/m43op2/qualification.json'
    assert operational_qualification(operation, executor_sha256=source,
        settings_sha256=executor.settings_sha256, execution_backend='linux_docker')['passed']
    wheel = root / 'build/m11-wheel-m43-final-qualified-20261101/localforge-0.1.0.dev0-py3-none-any.whl'
    assert digest(wheel) == identity.wheel_sha256
    files = [prior, operation, wheel, vm / 'q43-2/qualification.json', Path(__file__).resolve(),
        root / 'logs/m11-v42-url-failure-diagnosis-20261101.json',
        root / 'logs/m11-v42-url-failed-state-20261101.sqlite3',
        root / 'scripts/inspect_m11_wheel_m43.py',
        root / 'scripts/replay_m43_caller_repair.py',
        root / 'scripts/resume_linux_vm_m43.ps1',
        root / 'tests/m11/test_worker_tool_guide.py',
        root / 'tests/m11/test_noop_patch.py',
        root / 'docs/m11-v43-caller-repair-guidance.md',
        root / 'tests/m11/test_truncated_response_recovery.py', root / 'tests/m5/test_worker.py',
        *[root / 'scripts' / name for name in ('start_m43_qualification.ps1',
            'finalize_m43_when_finished.ps1', 'compare_m43_when_qualified.ps1',
            'finalize_local_model_qualification.py', 'continue_qualified_local_comparisons.py')]]
    with zipfile.ZipFile(wheel) as archive:
        modules = [name for name in archive.namelist() if name.startswith('localforge/') and name.endswith('.py')]
        assert len(modules) == 111
        for name in modules:
            path = root / 'build/m43-final2-source' / name
            assert archive.read(name) == path.read_bytes() == (root / 'src' / name).read_bytes()
            files.append(path)
    for label, path in [('execution', vm / 'qualification.json'),
        ('operation-pointer', vm / 'benchmark-qualification.json')]:
        snapshot = root / f'logs/m11-v43-{label}-snapshot-20261101.json'
        with snapshot.open('xb') as output:
            output.write(path.read_bytes())
        files.append(snapshot)
    files.extend(root / 'logs' / name for name in (
        'm11-v43-full-final-20261101.xml', 'm11-v43-full-final-20261101.log',
        'm11-v43-focused-final-20261101.xml', 'm11-v43-focused-final-20261101.log',
        'm11-v43-package-final-20261101.log', 'm11-v43-linux-probes-final-20261101.log',
        'm11-v43-execution-seal-20261101.json', 'm11-v43-operations-final-20261101.log',
        'm11-v43-pre-trial-audit-final-20261101.json',
        'm11-v43-pre-change-audit-20261101.json', 'm11-v43-vm-resume-20261101.json'))
    record = {'status': 'in_progress', 'milestone': 'M11', 'source_cohort': 'M43-caller-repair-guidance',
        'updated_at': datetime.now(UTC).isoformat(), 'implementation_sha256': source,
        'settings_sha256': executor.settings_sha256, 'profile_sha256': CANDIDATE_MODEL.fingerprint,
        'approved_plan_sha256': old['approved_plan_sha256'], 'wheel_sha256': identity.wheel_sha256,
        'application_qualification': 'passed', 'full_regression': suite.attrib, 'focused_passed': 59,
        'packaged_modules': 111, 'operational': 'passed', 'model_promoted': False,
        'release_gate_passed': False, 'cloud_calls': 0,
        'artifact_sha256': {p.relative_to(root).as_posix(): digest(p) for p in files},
        'exact_next_action': 'Launch the guarded M43 local pipeline and actively inspect its real '
            'project outcome. No scope/output/attempt increases and no cloud calls.'}
    path = root / 'logs/m11-v43-qualification-20261101.json'
    with path.open('x', encoding='utf-8') as output:
        json.dump(record, output, indent=2)
    (root / 'logs/m11-checkpoint-2026-10-26.json').write_bytes(path.read_bytes())
    print(json.dumps({'qualified': str(path), 'sha256': digest(path)}))


if __name__ == '__main__':
    main()
