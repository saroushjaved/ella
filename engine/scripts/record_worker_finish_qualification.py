"""Retain V28 qualification and diagnostic evidence without claiming release acceptance."""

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


def suite(path):
    result = ElementTree.parse(path).find('.//testsuite')
    if result is None or result.attrib['errors'] != '0' or result.attrib['failures'] != '0':
        raise ValueError('regression did not pass')
    return result.attrib


def record(assets):
    vm = assets / 'build/linux-vm'
    source = implementation_hash()
    identity = load_identity(vm / 'runtime/identity.json')
    require_qualification(vm, identity)
    operations_path = assets / 'build/m28op1/qualification.json'
    operations = json.loads(operations_path.read_bytes())
    settings = operations['settings_sha256']
    require_benchmark_qualification(vm, executor_sha256=source, settings_sha256=settings)
    operational = operational_qualification(operations_path, executor_sha256=source,
        settings_sha256=settings, execution_backend='linux_docker')
    if not operational['passed']:
        raise ValueError('operational evidence did not pass independent validation')
    seal = json.loads((assets / 'logs/m11-v28-execution-seal-20261026.json').read_bytes())
    if seal['implementation_sha256'] != source:
        raise ValueError('execution seal belongs to different source')
    wheel = assets / 'build/m11-wheel-v28-20261026/localforge-0.1.0.dev0-py3-none-any.whl'
    if digest(wheel) != identity.wheel_sha256:
        raise ValueError('wheel differs from guest identity')
    audit = json.loads((assets / 'logs/m11-v28-post-trial-audit-20261026.json').read_bytes())
    processes = json.loads((assets / 'logs/m11-v28-final-process-inventory-20261026.json').read_bytes())
    if audit['status'] != 'passed' or audit['remaining_containers'] or processes['processes']:
        raise ValueError('post-trial cleanup is incomplete')
    trial_root = assets / 'build/m28diag1'
    quality = json.loads((trial_root / 'summary.json').read_bytes())
    if quality['completed'] != 1 or len(quality['results']) != 1:
        raise ValueError('expected exactly one completed diagnostic')
    trial = quality['results'][0]
    metrics = trial['metrics']
    if (metrics['executor_sha256'] != source or metrics['settings_sha256'] != settings
        or metrics['supervisor_calls'] != 0 or metrics['unavailable_measurements']):
        raise ValueError('diagnostic pins, cloud boundary or measurements differ')
    state = trial_root / trial['trial'] / 'state'
    report = state / metrics['report_path']
    if digest(report) != metrics['report_sha256']:
        raise ValueError('report hash mismatch')
    runs = list(state.glob('projects/*/sandbox-runs/*/ownership.json'))
    if not runs or any(read_record(path, 'sandbox_ownership', SandboxOwnershipRecord,
        state_root=path.parent.parent.parent).state != 'stopped' for path in runs):
        raise ValueError('owned verification run did not stop')
    connection = sqlite3.connect((state / 'localforge.sqlite3').resolve().as_uri() + '?mode=ro', uri=True)
    connection.row_factory = sqlite3.Row
    try:
        tasks = [dict(row) for row in connection.execute('SELECT id,description,status FROM tasks')]
        events = {row[0]: row[1] for row in connection.execute(
            'SELECT event_type,count(*) FROM events GROUP BY event_type')}
        project_status = connection.execute('SELECT status FROM projects').fetchone()[0]
        failures = [dict(row) for row in connection.execute(
            'SELECT failure_class,count(*) AS count FROM attempts GROUP BY failure_class')]
    finally:
        connection.close()
    prior_path = assets / 'logs/m11-v27-checkpoint-before-v28-20261026.json'
    prior = json.loads(prior_path.read_bytes())
    if digest(assets / 'docs/localforge-approved-plan.md') != prior['approved_plan_sha256']:
        raise ValueError('original approved plan changed')
    next_action = ('Inspect V28 amounts repeated unchanged patches after failing checks and storage '
        'unavailable-import/policy-rejection/read loops. Both successful tasks completed immediately '
        'after passing checks; preserve the validated finish step. Address only demonstrated general '
        'quality blockers. The finish step and infrastructure qualification do not establish '
        'reproducible representative acceptance or the complete comparison matrix. Qualify any source '
        'change as a fresh cohort before further trials. Preserve prior roots and all model/security '
        'pins; no protected implementation injection, cap increase, M9 repeat or implicit cloud authorization.')
    files = [operations_path, vm / 'qualification.json', vm / 'benchmark-qualification.json',
        vm / 'q28-1/qualification.json', wheel, trial_root / 'summary.json',
        trial_root / trial['trial'] / 'record.json', report, prior_path,
        assets / 'docs/m11-v28-worker-finish.md', assets / 'docs/m11-v28-linux-diagnostic.md',
        assets / 'docs/linux-executor.toml', assets / 'scripts/record_worker_finish_qualification.py',
        assets / 'scripts/seal_linux_qualification.py', assets / 'scripts/inspect_m11_wheel.py', *runs]
    files += list(state.glob('projects/*/repair-feedback/*.json'))
    files += list(state.glob('projects/*/model-audits/*.json'))
    files += [path for path in (assets / 'logs').glob('m11-v28*20261026.*')
        if path.suffix in {'.log', '.xml', '.json'} and path.name != 'm11-v28-qualification-20261026.json']
    validation = suite(assets / 'logs/m11-v28-regression-20261026.xml')
    checkpoint = {'schema_version': 1, 'milestone': 'M11', 'status': 'in_progress',
        'source_cohort': 'v28-source-bound-worker-finish', 'updated_at': datetime.now(UTC).isoformat(),
        'implementation_sha256': source, 'settings_sha256': settings,
        'approved_plan_sha256': prior['approved_plan_sha256'], 'wheel': str(wheel),
        'wheel_sha256': identity.wheel_sha256, 'packaged_python_file_count': seal['packaged_python_files'],
        'all_packaged_python_matches_source': True,
        'full_validation': {'exit_code': 0, 'cwd': str(assets), 'junit': validation,
            'passed': seal['passed'], 'skipped': seal['skipped']},
        'focused_validation': {'exit_code': 0, 'cwd': str(assets),
            'junit': suite(assets / 'logs/m11-v28-focused-20261026.xml')},
        'conductor_validation': {'exit_code': 0,
            'junit': suite(assets / 'logs/m11-v28-flow-20261026.xml')},
        'linux_identity': identity.model_dump(mode='json'), 'execution_qualification': 'passed',
        'operational_qualification': operational, 'benchmark_timeout_seconds': 900,
        'final_audit': audit, 'process_inventory': processes, 'quality_summary': quality,
        'diagnostic_evidence': {'tasks': tasks, 'events': events, 'project_status': project_status,
            'attempt_failure_counts': failures, 'owned_runs_stopped': len(runs), 'harness_exit_code': 1},
        'release_gate_passed': quality['release_gate_passed'],
        'pending_processes': ['intentional dedicated VM; no model process or workload containers'],
        'prior_checkpoint': prior_path.relative_to(assets).as_posix(),
        'artifact_sha256': {path.relative_to(assets).as_posix(): digest(path) for path in files},
        'exact_next_action': next_action}
    encoded = (json.dumps(checkpoint, indent=2) + '\n').encode()
    frozen = assets / 'logs/m11-v28-qualification-20261026.json'
    with frozen.open('xb') as output:
        output.write(encoded)
    (assets / 'logs/m11-checkpoint-2026-10-26.json').write_bytes(encoded)
    handoff = assets / 'implementation.md'
    old = handoff.read_bytes()
    start = old.index(b'## Current handoff')
    current = ('## Current handoff (2026-10-27, V28 worker finish qualified)\n\n'
        'Read logs/m11-checkpoint-2026-10-26.json and docs/m11-v28-linux-diagnostic.md.\n'
        f'M11 in progress. Full regression: {seal["passed"]} passed, {seal["skipped"]} known skip.\n'
        f'Source: {source}. Wheel: {identity.wheel_sha256}.\n'
        'Execution q28-1 and operations m28op1 qualified. Diagnostic m28diag1: '
        f'{metrics["locally_completed"]}/{metrics["canonical_count"]} tasks integrated; '
        f'acceptance {metrics["acceptance_success"]}. No cloud calls.\n' + next_action + '\n\n').encode()
    handoff.write_bytes(old[:start] + current + old[start:].replace(b'## Current handoff', b'## Earlier handoff', 1))
    progress = assets / 'progress.md'
    old = progress.read_bytes()
    start = old.index(b'## Exact next action')
    end = old.index(b'\n## ', start + 3)
    old = old[:start] + ('## Exact next action\n\n' + next_action + '\n').encode() + old[end:]
    entry = (f'\n\n## V28 qualification complete; M11 in_progress ({checkpoint["updated_at"]})\n\n'
        f'Full {seal["passed"]} passed/{seal["skipped"]} known skip in {validation["time"]}s, exit0. '
        'Focused100pass and conductor3pass; scoped Ruff, compilation, offline wheel and isolated package '
        f'inspection passed. All {seal["packaged_python_files"]} modules match current source {source}. '
        'Fresh q28-1 live isolation/resource/tamper/cancellation/recovery probes and m28op1 prerequisites '
        'and operational regression passed. '
        f'Diagnostic m28diag1 integrated {metrics["locally_completed"]}/{metrics["canonical_count"]}; '
        f'acceptance {metrics["acceptance_success"]}, {metrics["attempts"]} attempts, '
        f'{events.get("local_model_usage", 0)} local calls. No cloud calls. '
        f'{len(runs)} owned verification runs stopped; final live audit and process inventory passed. '
        'VM intentionally running. Original plan and model/security pins preserved. '
        'Immutable evidence and artifact hashes retained in the V28 checkpoint.\n'
        'Exact next action: ' + next_action + '\n')
    progress.write_bytes(old + entry.encode())
    print(json.dumps({'status': 'checkpoint_recorded', 'path': str(frozen), 'sha256': digest(frozen)}))


if __name__ == '__main__':
    record(Path(__file__).resolve().parents[1])
