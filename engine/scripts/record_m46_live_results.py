"""Retain settled M46 trial results and cleanup evidence without promotion."""
import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from localforge.benchmarks.harness import TrialRecord, implementation_hash
from localforge.conductor.recovery_records import SandboxOwnershipRecord, read_record

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    prefix = 'm11-v46-fresh-20261104-approved'
    status_path = ROOT / 'logs' / f'{prefix}-status.json'
    status = json.loads(status_path.read_bytes())
    assert status['stage'] == 'trials_finished', 'controller has not settled all launched trials'
    qualification = ROOT / 'logs/m11-v46-qualification-20261104.json'
    application = json.loads(qualification.read_bytes())
    assert implementation_hash() == application['implementation_sha256']
    for name, expected in application['artifact_sha256'].items():
        assert digest(ROOT / name) == expected, name
    audit_path = ROOT / 'logs' / f'{prefix}-post-trial-audit.log'
    audit = json.loads(audit_path.read_bytes())
    assert audit['status'] == 'passed' and audit['remaining_containers'] == []
    processes_path = ROOT / 'logs/m11-v46-final-process-inventory-20261104.json'
    assert json.loads(processes_path.read_bytes())['model_processes'] == []
    cohort = ROOT / 'build/m46candidate-20261104-approved'
    artifacts = [qualification, status_path, audit_path, processes_path,
        cohort / 'candidate-identity.json', cohort / 'summary.json', Path(__file__).resolve(),
        ROOT / 'logs' / f'{prefix}-local-trials.log']
    results = []
    for path in sorted(cohort.glob('*/*/r*/record.json')):
        trial = TrialRecord.model_validate_json(path.read_bytes())
        assert trial.status in ('complete', 'blocked')
        assert trial.benchmark_id in ('expense_cli', 'url_shortener', 'job_service')
        metrics = trial.result
        assert trial.executor_sha256 == application['implementation_sha256']
        assert trial.settings_sha256 == application['settings_sha256']
        state = path.parent / 'state'
        if metrics is not None:
            assert metrics.supervisor_calls == 0 and metrics.frontier_assisted == metrics.human_rescued == 0
            report = state / metrics.report_path
            assert digest(report) == metrics.report_sha256
            artifacts.append(report)
        runs = list(path.parent.rglob('sandbox-runs/*/ownership.json'))
        assert runs or trial.status == 'blocked'
        for owner in runs:
            assert read_record(owner, 'sandbox_ownership', SandboxOwnershipRecord,
                state_root=owner.parent.parent.parent).state == 'stopped'
        db = state / 'localforge.sqlite3'
        connection = sqlite3.connect(db.resolve().as_uri() + '?mode=ro', uri=True)
        connection.row_factory = sqlite3.Row
        try:
            tasks = [dict(row) for row in connection.execute('SELECT id,description,status FROM tasks')]
            attempts = [dict(row) for row in connection.execute(
                'SELECT task_id,ordinal,kind,status,failure_class,failure_fingerprint FROM attempts ORDER BY created_at')]
            events = {row[0]: row[1] for row in connection.execute('SELECT event_type,count(*) FROM events GROUP BY event_type')}
            snapshot = ROOT / 'logs' / f'm11-v46-{trial.benchmark_id}-r{trial.repetition:03d}-state-20261104.sqlite3'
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
        results.append(dict(trial=path.parent.relative_to(cohort).as_posix(),
            status=trial.status, reason=trial.reason,
            metrics=metrics.model_dump(mode='json') if metrics is not None else None,
            tasks=tasks, attempts=attempts,
            event_counts=events, owned_runs_stopped=len(runs)))
        artifacts.extend([path, *runs])
        artifacts.extend(state.glob('projects/*/model-audits/*.json'))
        artifacts.extend(state.glob('projects/*/repair-feedback/*.json'))
    assert results
    record = dict(status='in_progress', milestone='M11', updated_at=datetime.now(UTC).isoformat(),
        implementation_sha256=application['implementation_sha256'], application_qualification='passed',
        live_trials=results, accepted_trials=sum(bool(item['metrics'] and item['metrics']['acceptance_success']) for item in results),
        model_promoted=False, release_gate_passed=False, cloud_calls=0,
        cleanup='passed', artifact_sha256={p.relative_to(ROOT).as_posix():digest(p) for p in artifacts})
    destination = ROOT / 'logs/m11-v46-live-results-20261104.json'
    with destination.open('x', encoding='utf-8') as output:
        json.dump(record, output, indent=2)
        output.write('\n')
    print(json.dumps(dict(record=str(destination), sha256=digest(destination),
        trials=len(results), accepted_trials=record['accepted_trials'], release_gate_passed=False)))


if __name__ == '__main__':
    main()
