"""Seal V35 evidence after independent validation; preserve the prior checkpoint."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from xml.etree import ElementTree

from localforge.benchmarks.harness import implementation_hash
from localforge.benchmarks.operations import operational_qualification
from localforge.conductor.recovery_records import SandboxOwnershipRecord, read_record
from localforge.linux_executor.contracts import (
    load_identity,
    require_benchmark_qualification,
    require_qualification,
)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def record(assets):
    vm = assets / 'build/linux-vm'
    source = implementation_hash()
    identity = load_identity(vm / 'runtime/identity.json')
    require_qualification(vm, identity)
    operations_path = assets / 'build/m35op1/qualification.json'
    settings = json.loads(operations_path.read_bytes())['settings_sha256']
    require_benchmark_qualification(vm, executor_sha256=source, settings_sha256=settings)
    operations = operational_qualification(operations_path, executor_sha256=source,
        settings_sha256=settings, execution_backend='linux_docker')
    if not operations['passed']:
        raise ValueError('operational qualification failed')
    seal_path = assets / 'logs/m11-v35-execution-seal-20261031.json'
    seal = json.loads(seal_path.read_bytes())
    if seal['implementation_sha256'] != source:
        raise ValueError('execution seal source mismatch')
    wheel = assets / 'build/m11-wheel-v35-20261031/localforge-0.1.0.dev0-py3-none-any.whl'
    if digest(wheel) != identity.wheel_sha256:
        raise ValueError('guest wheel mismatch')
    audit_path = assets / 'logs/m11-v35-post-trial-audit-20261031.json'
    audit = json.loads(audit_path.read_bytes())
    process_path = assets / 'logs/m11-v35-final-process-inventory-20261031.json'
    processes = json.loads(process_path.read_bytes())
    if audit['status'] != 'passed' or audit['remaining_containers'] or processes['processes']:
        raise ValueError('cleanup is incomplete')
    trial_root = assets / 'build/m35review1'
    quality = json.loads((trial_root / 'summary.json').read_bytes())
    if quality['completed'] != 1 or len(quality['results']) != 1:
        raise ValueError('expected exactly one diagnostic')
    # summary.json is a derived suite view and will change as new immutable
    # trials finish. Seal this diagnostic's exact view independently.
    quality_snapshot = assets / 'logs/m11-v35-quality-snapshot-20261031.json'
    with quality_snapshot.open('xb') as output:
        output.write((trial_root / 'summary.json').read_bytes())
    trial = quality['results'][0]
    metrics = trial['metrics']
    diagnostic_log = (assets / 'logs/m11-v35-diagnostic-20261031.log').read_text()
    if 'Task was destroyed but it is pending' in diagnostic_log:
        raise ValueError('reducer shutdown warning persists')
    if (metrics['executor_sha256'] != source or metrics['settings_sha256'] != settings
        or metrics['supervisor_calls'] != 0 or metrics['unavailable_measurements']):
        raise ValueError('diagnostic pins or measurements differ')
    state = trial_root / trial['trial'] / 'state'
    report = state / metrics['report_path']
    if digest(report) != metrics['report_sha256']:
        raise ValueError('report hash mismatch')
    runs = list(state.glob('projects/*/sandbox-runs/*/ownership.json'))
    if not runs or any(read_record(path, 'sandbox_ownership', SandboxOwnershipRecord,
        state_root=path.parent.parent.parent).state != 'stopped' for path in runs):
        raise ValueError('owned run not stopped')
    with sqlite3.connect((state / 'localforge.sqlite3').resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.row_factory = sqlite3.Row
        tasks = [dict(row) for row in db.execute('SELECT id,description,status FROM tasks')]
        events = dict(db.execute('SELECT event_type,count(*) FROM events GROUP BY event_type'))
        project_status = db.execute('SELECT status FROM projects').fetchone()[0]
    current = assets / 'logs/m11-checkpoint-2026-10-26.json'
    previous = json.loads(current.read_bytes())
    if digest(assets / 'docs/localforge-approved-plan.md') != previous['approved_plan_sha256']:
        raise ValueError('approved plan changed')
    prior = assets / 'logs/m11-checkpoint-before-v35-20261031.json'
    with prior.open('xb') as output:
        output.write(current.read_bytes())
    suites = {}
    for name, filename in [('full', 'm11-v35-full-20261031.xml'),
                           ('focused', 'm11-v35-focused-20261031.xml')]:
        suite = ElementTree.parse(assets / 'logs' / filename).find('.//testsuite')
        if suite is None or suite.attrib['errors'] != '0' or suite.attrib['failures'] != '0':
            raise ValueError('regression failed')
        suites[name] = suite.attrib
    files = [operations_path, vm / 'qualification.json', vm / 'benchmark-qualification.json',
        vm / 'q35-1/qualification.json', wheel, quality_snapshot,
        trial_root / trial['trial'] / 'record.json', report, prior, seal_path, audit_path, process_path,
        assets / 'docs/m11-v33-context-budget.md', assets / 'docs/m11-v35-linux-diagnostic.md',
        assets / 'docs/linux-executor.toml',
        Path(__file__).resolve(), *runs]
    files += list(state.glob('projects/*/repair-feedback/*.json'))
    files += list(state.glob('projects/*/model-audits/*.json'))
    files += [assets / 'tests/m11' / name for name in (
        'test_finish_profile_checks.py', 'test_required_inspection.py',
        'test_sandbox_admission.py', 'test_worker_finish_conductor.py',
        'test_cumulative_repair.py', 'test_repair_context.py')]
    files += [assets / 'scripts/inspect_m11_wheel_v33.py']
    files += [assets / 'tests/m11/test_reliable_generation.py',
        assets / 'scripts/replay_worker_generation.py',
        assets / 'build/m32-replay1/results.json', assets / 'build/m32-replay2/results.json']
    files += [assets / 'tests/m4/test_context_provider.py',
        assets / 'tests/m11/test_repair_diagnosis.py',
        assets / 'docs/m11-v35-repair-diagnosis.md',
        assets / 'build/m35-review-guidance1/results.json',
        assets / 'build/m35-review-evidence1/results.json',
        assets / 'build/m35-review-diagnosis1/results.json',
        assets / 'scripts/replay_context_error.py',
        assets / 'docs/m11-v33-linux-diagnostic.md',
        assets / 'build/m34review1/summary.json',
        assets / 'logs/m11-v33-interrupted-recovery-20261031.log',
        assets / 'logs/m11-v33-post-trial-audit-20261031.json',
        assets / 'tests/m11/test_repair_source_context.py',
        assets / 'build/m32-repair-replay1/results.json',
        assets / 'build/m33-reasoning-replay1/results.json',
        assets / 'build/m33-source-review-replay3/result.json',
        assets / 'build/m33-native-review-replay1/result.json']
    files += [path for path in (assets / 'logs').glob('m11-v35*20261031.*')
        if path.suffix in {'.log', '.xml', '.json'} and path.name not in {'m11-v35-qualification-20261031.json', 'm11-v35-checkpoint-record-20261031.log'}]
    checkpoint = {'schema_version': 1, 'milestone': 'M11', 'status': 'in_progress',
        'source_cohort': 'v35-valid-review-diagnosis', 'updated_at': datetime.now(UTC).isoformat(),
        'implementation_sha256': source, 'settings_sha256': settings,
        'approved_plan_sha256': previous['approved_plan_sha256'], 'wheel': str(wheel),
        'wheel_sha256': identity.wheel_sha256, 'packaged_python_file_count': seal['packaged_python_files'],
        'all_packaged_python_matches_source': True,
        'full_validation': {'exit_code': 0, 'cwd': str(assets), 'junit': suites['full'],
            'passed': seal['passed'], 'skipped': seal['skipped']},
        'focused_validation': {'exit_code': 0, 'cwd': str(assets), 'junit': suites['focused']},
        'linux_identity': identity.model_dump(mode='json'), 'execution_qualification': 'passed',
        'operational_qualification': operations, 'benchmark_timeout_seconds': 900,
        'final_audit': audit, 'process_inventory': processes, 'quality_summary': quality,
        'diagnostic_evidence': {'tasks': tasks, 'events': events, 'project_status': project_status,
            'owned_runs_stopped': len(runs), 'harness_exit_code': 1},
        'release_gate_passed': quality['release_gate_passed'],
        'pending_processes': ['intentional dedicated VM; no model process or workload containers'],
        'prior_checkpoint': prior.relative_to(assets).as_posix(),
        'artifact_sha256': {path.relative_to(assets).as_posix(): digest(path) for path in files},
        'reducer_shutdown_warning': False,
        'local_sampling': {'temperature': 0.0, 'repeat_penalty': 1.05, 'repeat_last_n': 256},
        'known_issues': [] if metrics['acceptance_success'] else ['Representative diagnostic acceptance failed'],
        'exact_next_action': (
            'Repeat the passing local configuration to establish reproducibility, then progress '
            'the representative project comparisons within existing authorization.'
            if metrics['acceptance_success'] else
            'Inspect the retained V35 reviewer and worker audits against failed check evidence; '
            'address only demonstrated general blockers and qualify any new source cohort.')
            + ' Preserve model/security pins, prior evidence and the cloud boundary. '
            'M11 remains open until representative acceptance and comparison gates pass.'}
    encoded = (json.dumps(checkpoint, indent=2) + '\n').encode()
    frozen = assets / 'logs/m11-v35-qualification-20261031.json'
    with frozen.open('xb') as output:
        output.write(encoded)
    current.write_bytes(encoded)
    print(json.dumps({'status': 'checkpoint_recorded', 'path': str(frozen), 'sha256': digest(frozen)}))


if __name__ == '__main__':
    record(Path(__file__).resolve().parents[1])
