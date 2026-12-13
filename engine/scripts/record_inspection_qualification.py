"""Seal V27 inspection evidence after qualification and the local diagnostic."""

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
    identity = load_identity(vm / 'runtime/identity.json')
    require_qualification(vm, identity)
    operations_path = assets / 'build/m27op1/qualification.json'
    operations = json.loads(operations_path.read_bytes())
    source, settings = implementation_hash(), operations['settings_sha256']
    require_benchmark_qualification(vm, executor_sha256=source, settings_sha256=settings)
    validated = operational_qualification(operations_path, executor_sha256=source,
        settings_sha256=settings, execution_backend='linux_docker')
    assert validated['passed']
    seal = json.loads((assets / 'logs/m11-v27-execution-seal-20261026.json').read_bytes())
    assert seal['implementation_sha256'] == source
    suite = ElementTree.parse(assets / 'logs/m11-v27-regression-20261026.xml').find('.//testsuite')
    assert suite.attrib['errors'] == suite.attrib['failures'] == '0'
    audit = json.loads((assets / 'logs/m11-v27-post-trial-audit-20261026.json').read_bytes())
    assert audit['status'] == 'passed' and not audit['remaining_containers']
    trial_root = assets / 'build/m27diag1'
    quality = json.loads((trial_root / 'summary.json').read_bytes())
    assert quality['completed'] == len(quality['results']) == 1
    result = quality['results'][0]
    metrics = result['metrics']
    assert metrics['executor_sha256'] == source and metrics['settings_sha256'] == settings
    assert metrics['supervisor_calls'] == 0 and not metrics['unavailable_measurements']
    state = trial_root / result['trial'] / 'state'
    report = state / metrics['report_path']
    assert digest(report) == metrics['report_sha256']
    runs = list(state.glob('projects/*/sandbox-runs/*/ownership.json'))
    assert runs and all(read_record(path, 'sandbox_ownership', SandboxOwnershipRecord,
        state_root=path.parent.parent.parent).state == 'stopped' for path in runs)
    connection = sqlite3.connect((state / 'localforge.sqlite3').resolve().as_uri() + '?mode=ro', uri=True)
    connection.row_factory = sqlite3.Row
    try:
        tasks = [dict(row) for row in connection.execute('SELECT id,description,status FROM tasks')]
        events = {row[0]: row[1] for row in connection.execute(
            'SELECT event_type,count(*) FROM events GROUP BY event_type')}
        project_status = connection.execute('SELECT status FROM projects').fetchone()[0]
    finally:
        connection.close()
    files = [operations_path, vm / 'qualification.json', vm / 'benchmark-qualification.json',
        vm / 'q27-2/qualification.json', trial_root / 'summary.json',
        trial_root / result['trial'] / 'record.json', report, *runs,
        assets / 'docs/m11-v27-inspection-pagination.md', assets / 'docs/m11-v27-linux-diagnostic.md',
        assets / 'docs/linux-executor.toml',
        assets / 'scripts/record_inspection_qualification.py']
    files += list(state.glob('projects/*/repair-feedback/*.json'))
    files += list(state.glob('projects/*/model-audits/*.json'))
    files += [path for path in (assets / 'logs').glob('m11-v27*20261026.*')
              if path.suffix in {'.log', '.xml', '.json'} and 'qualification-' not in path.name]
    next_action = ('Trace the retained v27 post-check completion and reviewer-disabled handling: four attempts '
        'reported local reviewer unavailable and eight WorkerLimitError. Inspect bounded action sequences '
        'and compaction before addressing demonstrated general blockers. Pagination closes incomplete inspection '
        'but does not establish representative '
        'quality. Qualify any source change as a fresh cohort before more trials. Representative project '
        'acceptance and the comparison matrix remain open. Preserve all prior roots; no M9 repeat, '
        'protected implementation injection, cap increases or implicit cloud authorization.')
    checkpoint = {'schema_version': 1, 'milestone': 'M11', 'status': 'in_progress',
        'source_cohort': 'v27-inspection-pagination', 'updated_at': datetime.now(UTC).isoformat(),
        'implementation_sha256': source, 'settings_sha256': settings,
        'approved_plan_sha256': digest(assets / 'docs/localforge-approved-plan.md'),
        'wheel': str(assets / 'build/m11-wheel-v27b-20261026/localforge-0.1.0.dev0-py3-none-any.whl'),
        'wheel_sha256': identity.wheel_sha256, 'packaged_python_file_count': seal['packaged_python_files'],
        'all_packaged_python_matches_source': True,
        'full_validation': {'exit_code': 0, 'junit': suite.attrib,
                            'passed': seal['passed'], 'skipped': seal['skipped']},
        'focused_validation': {'exit_code': 0, 'passed': 144},
        'linux_identity': identity.model_dump(mode='json'), 'execution_qualification': 'passed',
        'operational_qualification': validated, 'benchmark_timeout_seconds': 900,
        'final_audit': audit, 'quality_summary': quality,
        'diagnostic_evidence': {'tasks': tasks, 'events': events, 'project_status': project_status,
            'owned_runs_stopped': len(runs), 'harness_exit_code': 1},
        'release_gate_passed': quality['release_gate_passed'],
        'pending_processes': ['intentional dedicated VM; no workload container or model process'],
        'prior_checkpoint': 'logs/m11-v26-checkpoint-before-v27-20261026.json',
        'artifact_sha256': {path.relative_to(assets).as_posix(): digest(path) for path in files},
        'exact_next_action': next_action}
    assert not quality['release_gate_passed']
    encoded = (json.dumps(checkpoint, indent=2) + '\n').encode()
    frozen = assets / 'logs/m11-v27-qualification-20261026.json'
    with frozen.open('xb') as output:
        output.write(encoded)
    (assets / 'logs/m11-checkpoint-2026-10-26.json').write_bytes(encoded)
    path = assets / 'implementation.md'
    data = path.read_bytes()
    start = data.index(b'## Current handoff')
    current = ('## Current handoff (2026-10-26, v27 inspection qualified)\n\n'
        'Read logs/m11-checkpoint-2026-10-26.json and docs/m11-v27-inspection-pagination.md.\n'
        f'M11 in progress. Full regression: {seal["passed"]} passed, {seal["skipped"]} known skip.\n'
        f'Source: {source}.\nWheel: {identity.wheel_sha256}.\n'
        'Execution q27-2 and operations m27op1 qualified. Local diagnostic m27diag1:\n'
        f'{metrics["locally_completed"]}/{metrics["canonical_count"]} tasks integrated; '
        f'acceptance {metrics["acceptance_success"]}. No cloud calls.\n' + next_action + '\n\n').encode()
    path.write_bytes(data[:start] + current + data[start:].replace(b'## Current handoff', b'## Earlier handoff', 1))
    path = assets / 'progress.md'
    data = path.read_bytes()
    start, end = data.index(b'## Exact next action'), data.index(b'## 2026-09-23')
    data = data[:start] + ('## Exact next action\n\n' + next_action + '\n\n').encode() + data[end:]
    entry = (f'\n\n## V27 qualification complete; M11 in_progress ({checkpoint["updated_at"]})\n\n'
        f'Full {seal["passed"]} passed/{seal["skipped"]} known skip in {suite.attrib["time"]}s, exit0. '
        'Focused144pass exit0; scoped lint/compile/offline wheel/isolated inspection exit0. '
        f'All {seal["packaged_python_files"]} packaged modules match source {source}. '
        'Fresh q27-2 live probes, execution seal, m27op1 fixed dependency/operational regression '
        'and post-trial audit passed. Source/model/image/security caps preserved. '
        f'Diagnostic m27diag1: {metrics["locally_completed"]}/{metrics["canonical_count"]} integrated; '
        f'acceptance {metrics["acceptance_success"]}; harness exit1 for open release gate. '
        f'{len(runs)} owned runs stopped; no model/cloud process remains. VM intentionally running. '
        'No representative-success or rate claim. Artifacts/hashes in checkpoint. '
        'Initial focused command had nonexistent test path (exit1, no tests); two offline build '
        'attempts used the wrong dependency/cache selection (exit2); successful run used the '
        'existing .cache/uv. Initial lint found preexisting import issues in the touched contract '
        'module; fixed and revalidated before the qualified wheel/full run. The initial full regression '
        'failed the unchanged 3000-byte prompt budget; shortened wording and rebuilt/requalified q27-2. '
        'VM was off on continuation; verified its ID/disk and resumed it. Early SSH retries failed during '
        'startup; the subsequent pinned install and qualification passed. All earlier logs retained.\n'
        'Exact next action: ' + next_action + '\n')
    path.write_bytes(data + entry.encode())
    print(json.dumps({'status': 'checkpoint_recorded', 'path': str(frozen), 'sha256': digest(frozen)}))


if __name__ == '__main__':
    record(Path(__file__).resolve().parents[1])
