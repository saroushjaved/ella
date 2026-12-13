"""Seal the separate short-root URL diagnostic and cleanup without promotion."""
import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from localforge.benchmarks.harness import TrialRecord, implementation_hash
from localforge.benchmarks.catalog import load_project, manifest_hash
from localforge.conductor.recovery_records import SandboxOwnershipRecord, read_record

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    previous = ROOT / 'logs/m11-v46-live-results-20261104.json'
    prior = json.loads(previous.read_bytes())
    assert implementation_hash() == prior['implementation_sha256']
    for name, expected in prior['artifact_sha256'].items():
        assert digest(ROOT / name) == expected, name
    cohort = ROOT / 'build/m46url1'
    path = cohort / 'url_shortener/w1-s1-r1-a0/r001/record.json'
    trial = TrialRecord.model_validate_json(path.read_bytes())
    assert trial.status in ('complete', 'blocked')
    assert trial.executor_sha256 == implementation_hash()
    assert trial.fixture_hash == manifest_hash(load_project('url_shortener'))
    identity_path = cohort / 'candidate-identity.json'
    identity = json.loads(identity_path.read_bytes())
    assert identity['cloud_calls_authorized'] is False
    runner = ROOT / 'scripts/qualify_m46_url.py'
    assert digest(runner) == identity['qualification_runner_sha256']
    audit_path = ROOT / 'logs/m11-v46-url-short-post-audit-ready-20261104.json'
    audit = json.loads(audit_path.read_bytes())
    assert audit['status'] == 'passed' and audit['remaining_containers'] == []
    processes = ROOT / 'logs/m11-v46-url-final-processes-20261104.json'
    assert json.loads(processes.read_bytes())['model_processes'] == []
    artifacts = [previous, path, identity_path, runner, audit_path, processes,
        cohort / 'summary.json', ROOT / 'logs/m11-v46-url-short-20261104.log', Path(__file__).resolve(),
        ROOT / 'scripts/replay_m46_worktree_startup.py',
        ROOT / 'build/m46-worktree-replay-20261104-2/result.json',
        ROOT / 'build/m46-worktree-replay-20261104-short/result.json']
    artifacts.extend(ROOT.glob('logs/m11-v46-url-before-recovery-*-20261104.*'))
    artifacts.extend(ROOT.glob('logs/m11-v46-url-interruption-recovery-20261104.*'))
    artifacts.append(ROOT / 'scripts/recover_m46_url_interruption.py')
    artifacts.extend(ROOT.glob('logs/m11-v46-url-interruption-*-20261104.*'))
    artifacts.append(ROOT / 'logs/m11-v46-vm-resume-after-interruption-20261104.json')
    artifacts.append(ROOT / 'logs/m11-v46-url-short-post-audit-20261104.json')
    state = path.parent / 'state'
    metrics = trial.result
    if metrics is not None:
        assert metrics.supervisor_calls == 0 and metrics.frontier_assisted == metrics.human_rescued == 0
        assert metrics.settings_sha256 == identity['settings_sha256']
        report = state / metrics.report_path
        assert digest(report) == metrics.report_sha256
        artifacts.append(report)
    runs = list(path.parent.rglob('sandbox-runs/*/ownership.json'))
    for owner in runs:
        assert read_record(owner, 'sandbox_ownership', SandboxOwnershipRecord,
            state_root=owner.parent.parent.parent).state == 'stopped'
    artifacts.extend(runs)
    calls = list((cohort / 'qualification-budgets/url_shortener/w1-s1-r1-a0/r001').glob('call-*.json'))
    assert len(calls) <= 512
    artifacts.extend(calls)
    artifacts.extend(state.glob('projects/*/model-audits/*.json'))
    artifacts.extend(state.glob('projects/*/repair-feedback/*.json'))
    connection = sqlite3.connect((state / 'localforge.sqlite3').resolve().as_uri() + '?mode=ro', uri=True)
    connection.row_factory = sqlite3.Row
    try:
        tasks = [dict(row) for row in connection.execute('SELECT id,description,status FROM tasks')]
        attempts = [dict(row) for row in connection.execute(
            'SELECT task_id,ordinal,kind,status,failure_class,failure_fingerprint FROM attempts ORDER BY created_at')]
        events = {row[0]:row[1] for row in connection.execute('SELECT event_type,count(*) FROM events GROUP BY event_type')}
        snapshot = ROOT / 'logs/m11-v46-url-short-state-20261104.sqlite3'
        with snapshot.open('xb'):
            pass
        destination = sqlite3.connect(snapshot)
        try:
            connection.backup(destination)
        finally:
            destination.close()
        artifacts.append(snapshot)
    finally:
        connection.close()
    record = dict(status='in_progress', milestone='M11', updated_at=datetime.now(UTC).isoformat(),
        implementation_sha256=implementation_hash(), settings_sha256=identity['settings_sha256'],
        application_qualification='passed', prior_expense_acceptance=True,
        url_status=trial.status, url_reason=trial.reason,
        url_metrics=metrics.model_dump(mode='json') if metrics is not None else None,
        tasks=tasks, attempts=attempts, event_counts=events, owned_runs_stopped=len(runs),
        reserved_local_calls=len(calls),
        cleanup='passed', cloud_calls=0, model_promoted=False, release_gate_passed=False,
        reproducibility='unverified', artifact_sha256={p.relative_to(ROOT).as_posix():digest(p) for p in artifacts})
    output = ROOT / 'logs/m11-v46-url-results-20261104.json'
    with output.open('x', encoding='utf-8') as stream:
        json.dump(record, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(record=str(output), sha256=digest(output),
        accepted=bool(metrics and metrics.acceptance_success), release_gate_passed=False)))


if __name__ == '__main__':
    main()
