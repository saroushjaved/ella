"""Read-only M46 evidence audit; never launch a runner, model, VM or test suite."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import tomllib
import zipfile
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from xml.etree import ElementTree

from localforge.benchmarks.catalog import load_project, manifest_hash
from localforge.benchmarks.harness import LiveExecutor, TrialRecord, implementation_hash
from localforge.benchmarks.operations import operational_qualification
from localforge.config import Settings
from localforge.conductor.recovery_records import SandboxOwnershipRecord, read_record
from localforge.linux_executor.contracts import load_identity, require_benchmark_qualification, require_qualification
from localforge.models.profiles import CANDIDATE_MODEL

ROOT = Path(__file__).resolve().parents[1]
SOURCE = 'fc1e3d62c727e2d375abacdbc9ed530db7be8aad3d3cc192660ddab349cda851'
SEALS = {
    'logs/m11-v46-qualification-20261104.json': '3f11198da0ae54ce62ae8fb6994fa12a9d880638425479a459692de0a3b8fc72',
    'logs/m11-v46-live-results-20261104.json': '6805359ca664f09047bf86148fbe9dc718766dfeca991dd9c52cb9bb4ec33f32',
    'logs/m11-v46-url-results-20261104.json': 'f40789d9210983416f257f6c691c090e417e633dd9ea89a16c72cae91ee3d72d',
}


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def check_hash(path, expected):
    actual = digest(path)
    require(actual == expected, f'{path}: expected {expected}, got {actual}')


def read(path):
    return json.loads(path.read_bytes())


def regression(path):
    tree = ElementTree.parse(path)
    cases = tree.findall('.//testcase')
    require(cases and not any(case.find(tag) is not None for case in cases for tag in ('failure', 'error')), 'failed regression')
    skipped = [case.attrib['name'] for case in cases if case.find('skipped') is not None]
    return dict(passed=len(cases)-len(skipped), skipped=skipped, suite=tree.find('.//testsuite').attrib)


def state(path):
    connection = sqlite3.connect(path.resolve().as_uri() + '?mode=ro&immutable=1', uri=True)
    try:
        return dict(project_status=connection.execute('SELECT status FROM projects').fetchone()[0],
            tasks=dict(connection.execute('SELECT status,count(*) FROM tasks GROUP BY status').fetchall()),
            attempts=dict(connection.execute('SELECT status,count(*) FROM attempts GROUP BY status').fetchall()),
            active_tasks=connection.execute("SELECT count(*) FROM tasks WHERE active_attempt_id IS NOT NULL").fetchone()[0],
            events=dict(connection.execute('SELECT event_type,count(*) FROM events GROUP BY event_type').fetchall()))
    finally:
        connection.close()


def calls(root, project):
    identity = read(root / 'candidate-identity.json')
    files = sorted((root / f'qualification-budgets/{project}/w1-s1-r1-a0/r001').glob('call-*.json'))
    rows = [read(path) for path in files]
    require([row['ordinal'] for row in rows] == list(range(1, len(rows)+1)), 'call ledger gap')
    require(all(row['identity'] == identity for row in rows), 'call identity changed')
    require(len(rows) <= 512 and identity['cloud_calls_authorized'] is False, 'call policy changed')
    require(identity['profile_sha256'] == CANDIDATE_MODEL.fingerprint, 'model profile changed')
    return dict(reservations=len(rows), roles=dict(Counter(row['role'] for row in rows)))


def main():
    import sys
    output = Path(sys.argv[1]).resolve()
    require(output.parent.parent == ROOT / 'logs' and output.parent.name.startswith('m11-v46-url2-') and output.name == 'retained.json', 'invalid output')
    require(not output.exists(), 'audit output already exists; retain it')
    verified = {}
    edges = 0
    records = {}
    for name, expected in SEALS.items():
        check_hash(ROOT / name, expected)
        record = read(ROOT / name)
        records[name] = record
        require(record['implementation_sha256'] == SOURCE, f'seal source: {name}')
        for artifact, value in record['artifact_sha256'].items():
            path = (ROOT / artifact).resolve()
            require(path.is_relative_to(ROOT), 'artifact escaped workspace')
            check_hash(path, value)
            require(artifact not in verified or verified[artifact] == value, 'conflicting seals')
            verified[artifact] = value
            edges += 1
    check_hash(ROOT / 'logs/m11-v46-progress-audit-20261104.json', '4466ea3adb2dfac078bd63bb510e67b12b16f31bc316bfa29d849608ea4cb543')
    require(read(ROOT / 'logs/m11-v46-progress-audit-20261104.json')['seals'] == SEALS, 'audit seal list changed')
    require(len(verified) == 336, f'expected 336 artifacts, got {len(verified)}')
    actual = implementation_hash()
    require(actual == SOURCE, f'current source: expected {SOURCE}, got {actual}')
    snapshot = ROOT / 'build/m46-source-20261104-approved/localforge'
    require(implementation_hash(snapshot) == SOURCE, 'snapshot changed')
    require((ROOT / 'logs/m11-checkpoint-2026-10-26.json').read_bytes() ==
        (ROOT / 'logs/m11-v46-url-results-20261104.json').read_bytes(), 'current checkpoint differs')
    wheel = ROOT / 'build/m11-wheel-m46-20261104-approved/localforge-0.1.0.dev0-py3-none-any.whl'
    with zipfile.ZipFile(wheel) as archive:
        members = {name for name in archive.namelist() if name.startswith('localforge/') and name.endswith(('.py', '.json'))}
        expected = {path.relative_to(ROOT / 'src').as_posix() for path in (ROOT / 'src/localforge').rglob('*.py')}
        project_metadata = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))
        for package, patterns in project_metadata['tool']['setuptools']['package-data'].items():
            for pattern in patterns:
                expected.update(path.relative_to(ROOT / 'src').as_posix()
                    for path in (ROOT / 'src' / package.replace('.', '/')).glob(pattern))
        nonpackage_json = sorted(path.relative_to(ROOT / 'src').as_posix()
            for path in (ROOT / 'src/localforge').rglob('*.json')
            if path.relative_to(ROOT / 'src').as_posix() not in expected)
        require(members == expected, 'package member set differs')
        for name in members:
            require(archive.read(name) == (ROOT / 'src' / name).read_bytes() ==
                (snapshot.parent / name).read_bytes(), f'package source mismatch: {name}')
        modules = len([name for name in members if name.endswith('.py')])
    full = regression(ROOT / 'logs/m11-v46-fresh-20261104-approved-full.xml')
    require(full['passed'] == 1249 and full['skipped'] == ['test_symlink_in_exchange_is_rejected_when_supported'], 'unexpected full suite')
    operations_root = ROOT / 'build/m46op-20261104-approved'
    operations_suite = regression(operations_root / 'regression.xml')
    require(operations_suite['passed'] == 94 and not operations_suite['skipped'], 'unexpected operational suite')
    settings = Settings.from_toml(ROOT / 'docs/linux-executor-9b-qualification.toml')
    executor = LiveExecutor(assets_root=ROOT, settings=settings, timeout_seconds=7200)
    settings_pin = '4551409b16e6f9afb1e4c7a1128fe0f7b9f10d8fc41f8aab9ab8e4c32c628366'
    profile_pin = 'f8495fd788eb307074fde5e2ecf8042b0da54abee6c75a663f2f9766bbda091e'
    require(executor.settings_sha256 == settings_pin, f'settings: expected {settings_pin}, got {executor.settings_sha256}')
    require(CANDIDATE_MODEL.fingerprint == profile_pin, f'profile: expected {profile_pin}, got {CANDIDATE_MODEL.fingerprint}')
    check_hash(wheel, 'caaec800432a6b7f93258a68a88f50b9c24e7c57ffa50fd92aa2a6bb1745dc5e')
    vm = ROOT / 'build/linux-vm'
    identity = load_identity(vm / 'runtime/identity.json')
    require(digest(wheel) == identity.wheel_sha256, 'installed wheel pin changed')
    require_qualification(vm, identity)
    require_benchmark_qualification(vm, executor_sha256=SOURCE, settings_sha256=executor.settings_sha256)
    operations = operational_qualification(operations_root / 'qualification.json', executor_sha256=SOURCE,
        settings_sha256=executor.settings_sha256, execution_backend='linux_docker')
    require(operations['passed'], 'independent operational validation failed')
    require(executor.shared.server is None, 'audit must not start inference')
    cohort = ROOT / 'build/m46candidate-20261104-approved'
    expense = TrialRecord.model_validate_json((cohort / 'expense_cli/w1-s1-r1-a0/r001/record.json').read_bytes())
    require(expense.fixture_hash == manifest_hash(load_project('expense_cli')), 'expense fixture changed')
    require(expense.status == 'complete' and expense.result is not None and expense.result.acceptance_success, 'expense not accepted')
    require(expense.result.locally_completed == expense.result.canonical_count == 5 and
        not expense.result.unavailable_measurements and expense.result.supervisor_calls == 0, 'expense measurements')
    expense_state = state(ROOT / 'logs/m11-v46-expense_cli-r001-state-20261104.sqlite3')
    require(expense_state['project_status'] == 'succeeded' and expense_state['tasks'] == {'integrated':5}, 'expense state')
    url_root = ROOT / 'build/m46url1'
    url = TrialRecord.model_validate_json((url_root / 'url_shortener/w1-s1-r1-a0/r001/record.json').read_bytes())
    require(url.fixture_hash == manifest_hash(load_project('url_shortener')), 'URL fixture changed')
    require(url.status == 'blocked' and url.reason == 'execution_interrupted' and url.result is None, 'URL status')
    url_state = state(ROOT / 'logs/m11-v46-url-short-state-20261104.sqlite3')
    require(url_state['project_status'] == 'paused' and url_state['tasks'] == {'integrated':4,'pending':6}
        and url_state['attempts'] == {'interrupted':1,'passed':4} and not url_state['active_tasks'], 'URL recovery state')
    ownership = list((url_root / 'url_shortener/w1-s1-r1-a0/r001').rglob('sandbox-runs/*/ownership.json'))
    for path in ownership:
        require(read_record(path, 'sandbox_ownership', SandboxOwnershipRecord,
            state_root=path.parent.parent.parent).state == 'stopped', f'unstopped sandbox: {path}')
    require(len(ownership) == 31, 'ownership count changed')
    result = dict(audited_at=datetime.now(UTC).isoformat(), status='passed', audit_kind='retained_evidence_read_only',
        source_sha256=SOURCE, settings_sha256=executor.settings_sha256, profile_sha256=CANDIDATE_MODEL.fingerprint,
        seals=SEALS, checked_hash_references=edges, distinct_bound_artifacts=len(verified),
        full_regression=full, packaged_python_modules=modules,
        packaged_json_resources=len([name for name in members if name.endswith('.json')]),
        excluded_nonpackage_build_json=nonpackage_json, operational_regression=operations_suite,
        native_and_operational_evidence_valid=True, expense_metrics=expense.result.model_dump(mode='json'),
        expense_state=expense_state, expense_calls=calls(cohort,'expense_cli'),
        url_state=url_state, url_calls=calls(url_root,'url_shortener'), url_owned_runs_stopped=len(ownership),
        interruption_result='no acceptance result', live_health_reprobed=False, model_calls_by_audit=0,
        cloud_calls_by_audit=0, release_gate_passed=False,
        audit_script_sha256=digest(Path(__file__).resolve()))
    with output.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=str(output), sha256=digest(output), checked_hash_references=edges,
        distinct_bound_artifacts=len(verified), expense_calls=result['expense_calls'],
        url_calls=result['url_calls'], url_model_usage_events=url_state['events'].get('local_model_usage',0))))


if __name__ == '__main__':
    main()
