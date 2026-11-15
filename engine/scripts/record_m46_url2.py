"""Inspect the running URL diagnostic or seal its final evidence."""
import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing

from qualify_m46_url2 import (
    COHORT, EVIDENCE, PROFILE, ROOT, SEALS, SETTINGS, SOURCE, TRIAL_KEY,
    check_hash, digest, exclusive, read, require, utc,
)
from localforge.benchmarks.catalog import load_project, manifest_hash
from localforge.benchmarks.harness import REQUIRED_MEASUREMENTS, TrialRecord, implementation_hash
from localforge.conductor.recovery_records import SandboxOwnershipRecord, read_record
from localforge.errors import LocalForgeError
from localforge.observability.reports import ProjectReport

TRIAL = COHORT / TRIAL_KEY
STATE = TRIAL / 'state'
DATABASE = STATE / 'localforge.sqlite3'
JOURNAL = TRIAL / 'record.json'


def observe(database=DATABASE):
    paths = sorted((COHORT / 'qualification-budgets' / TRIAL_KEY).glob('call-*.json'))
    ledger = []
    for path in paths:
        try:
            ledger.append(read(path))
        except json.JSONDecodeError:
            if path != paths[-1] or database != DATABASE:
                raise
    reservations = Counter({'worker': 0, 'reviewer': 0})
    reservations.update(row['role'] for row in ledger)
    item = dict(reservations=dict(reservations), returned_usage={'worker': 0, 'reviewer': 0},
                tasks={}, attempts={}, event_counts={})
    if JOURNAL.is_file():
        trial = TrialRecord.model_validate_json(JOURNAL.read_bytes())
        item.update(status=trial.status, stage=trial.stage, reason=trial.reason,
                    acceptance_success=trial.result.acceptance_success if trial.result else None)
    if database.is_file():
        with closing(sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True, timeout=5)) as db:
            db.execute('BEGIN')
            item.update(
                tasks=dict(db.execute('SELECT status,count(*) FROM tasks GROUP BY status')),
                attempts=dict(db.execute('SELECT status,count(*) FROM attempts GROUP BY status')),
                projects=dict(db.execute('SELECT id,status FROM projects')),
                active_tasks=db.execute('SELECT count(*) FROM tasks WHERE active_attempt_id IS NOT NULL').fetchone()[0],
                returned_usage=dict({'worker': 0, 'reviewer': 0}, **dict(db.execute(
                    "SELECT json_extract(payload_json,'$.role'),count(*) FROM events "
                    "WHERE event_type='local_model_usage' GROUP BY 1"))),
                event_counts=dict(db.execute('SELECT event_type,count(*) FROM events GROUP BY event_type')),
                cloud_calls=db.execute('SELECT count(*) FROM model_calls').fetchone()[0],
                recent_events=db.execute(
                    "SELECT event_type,occurred_at FROM events WHERE event_type!='benchmark_host_sample' "
                    "ORDER BY sequence DESC LIMIT 3").fetchall())
    return item, paths, ledger


def backup(path):
    with path.open('xb'):
        pass
    with closing(sqlite3.connect(DATABASE.resolve().as_uri() + '?mode=ro', uri=True)) as source:
        with closing(sqlite3.connect(path)) as destination:
            source.backup(destination)


def seal():
    launched = (EVIDENCE / 'launch.json').is_file()
    output = EVIDENCE / ('outcome.json' if launched else 'readiness-blocked.json')
    require(not output.exists(), f'existing outcome: {output}')
    errors = []
    artifacts = [ROOT / 'scripts' / name for name in (
        'qualify_m46_url2.py', 'launch_m46_url2.ps1', 'record_m46_url2.py',
        'audit_m46_url2_prerequisites.py', 'resume_linux_vm_m46_url2.ps1',
        'inspect_m46_url2_owner.ps1', 'recover_m46_url2.py',
    )]
    for name, expected in SEALS.items():
        path = ROOT / name
        artifacts.append(path)
        try:
            check_hash(path, expected)
        except (OSError, ValueError, LocalForgeError) as error:
            errors.append(str(error))
    source = implementation_hash()
    if source != SOURCE:
        errors.append(f'source: expected {SOURCE}, got {source}')

    snapshot = EVIDENCE / 'state.sqlite3'
    snapshot_ready = False
    if DATABASE.exists():
        try:
            backup(snapshot)
            snapshot_ready = True
        except (OSError, sqlite3.Error) as error:
            errors.append(f'SQLite backup: {error}')
    try:
        item, ledger_files, ledger = observe(snapshot if snapshot_ready else DATABASE)
    except (OSError, ValueError, sqlite3.Error) as error:
        errors.append(f'trial counters: {error}')
        item, ledger_files, ledger = {}, sorted((COHORT / 'qualification-budgets' / TRIAL_KEY).glob('call-*.json')), []
    artifacts.extend(ledger_files)
    identity_path = COHORT / 'candidate-identity.json'
    if identity_path.is_file():
        artifacts.append(identity_path)
        identity = read(identity_path)
        if (identity['profile_sha256'] != PROFILE or identity['settings_sha256'] != SETTINGS
                or any(row['identity'] != identity for row in ledger)
                or [row['ordinal'] for row in ledger] != list(range(1, len(ledger)+1))
                or len(ledger) > 512):
            errors.append('candidate identity or reservation ledger invalid')
    if (COHORT / 'summary.json').is_file():
        artifacts.append(COHORT / 'summary.json')
    for pattern in ('projects/*/model-audits/*.json', 'projects/*/repair-feedback/*.json',
                    'model-server/*.log', 'projects/*/reports/*/*.json'):
        artifacts.extend(STATE.glob(pattern))
    ownership = sorted(TRIAL.rglob('sandbox-runs/*/ownership.json'))
    stopped = 0
    for path in ownership:
        artifacts.append(path)
        try:
            record = read_record(path, 'sandbox_ownership', SandboxOwnershipRecord,
                                 state_root=path.parent.parent.parent)
            require(record.state == 'stopped', f'unstopped executor ownership: {path}')
            stopped += 1
        except (OSError, ValueError, LocalForgeError) as error:
            errors.append(str(error))

    classification = 'blocked'
    trial = None
    if JOURNAL.is_file():
        artifacts.append(JOURNAL)
        try:
            trial = TrialRecord.model_validate_json(JOURNAL.read_bytes())
            spec = load_project('url_shortener')
            require(trial.fixture_hash == manifest_hash(spec) and trial.executor_sha256 == SOURCE
                    and trial.settings_sha256 == SETTINGS, 'trial fixture/source/settings binding failed')
            if trial.status == 'complete' and (metrics := trial.result) is not None:
                report_path = (STATE / metrics.report_path).resolve()
                require(report_path.is_relative_to(STATE), 'report path outside state')
                artifacts.append(report_path)
                check_hash(report_path, metrics.report_sha256)
                report = ProjectReport.model_validate_json(report_path.read_bytes())
                require(report.project_id == metrics.project_id == trial.project_id
                        and metrics.executor_sha256 == SOURCE and metrics.settings_sha256 == SETTINGS
                        and tuple(metrics.canonical_task_ids) == spec.canonical_task_ids
                        and metrics.canonical_count == 10 and report.tasks.total == 10
                        and metrics.supervisor_calls == metrics.human_rescued == metrics.frontier_assisted == 0
                        and item['cloud_calls'] == 0, 'report binding or local-only policy failed')
                if metrics.acceptance_success:
                    require(metrics.locally_completed == report.tasks.by_state.get('integrated') == 10
                            and item['tasks'] == {'integrated': 10} and not metrics.unavailable_measurements
                            and all(getattr(metrics, field) is not None for field in REQUIRED_MEASUREMENTS),
                            'acceptance measurements incomplete')
                    classification = 'accepted'
                else:
                    classification = 'measured_failed_acceptance'
        except (OSError, TypeError, ValueError, LocalForgeError) as error:
            errors.append(str(error))

    cleanup = 'not_applicable'
    if launched:
        cleanup = 'failed_or_unverified'
        try:
            post = read(EVIDENCE / 'cleanup-pass.stdout.txt')
            inventory = read(EVIDENCE / 'cleanup-processes.json')
            require(post['status'] == 'passed' and post['settings_sha256'] == SETTINGS
                    and post['remaining_containers'] == [] and stopped == len(ownership)
                    and inventory['owned_processes'] == [], 'cleanup gate failed')
            cleanup = 'passed'
        except (OSError, KeyError, ValueError) as error:
            errors.append(f'cleanup: {error}')
    artifacts.extend(path for path in EVIDENCE.iterdir() if path.is_file())
    hashes = {}
    for path in sorted(set(artifacts)):
        try:
            hashes[path.relative_to(ROOT).as_posix()] = digest(path)
        except OSError as error:
            errors.append(str(error))
    launch = read(EVIDENCE / 'launch.json') if launched else {}
    if not launched:
        item['cloud_calls'] = 0
    exit_file = EVIDENCE / 'runner-exit.json'
    exit_record = read(exit_file) if exit_file.is_file() else {}
    exclusive(output, dict(
        milestone='M11', status='in_progress', classification=classification,
        reason=(trial.reason if trial else 'runner_did_not_create_journal') if launched else 'executor_readiness_blocked',
        launched=launched, trial_root=COHORT.relative_to(ROOT).as_posix(),
        implementation_sha256=source, settings_sha256=SETTINGS, profile_sha256=PROFILE,
        started_utc=launch.get('started_utc'), deadline_utc=launch.get('deadline_utc'),
        ended_utc=exit_record.get('ended_utc'), recorded_utc=utc().isoformat(), runner_exit=exit_record,
        acceptance_measured=classification in ('accepted', 'measured_failed_acceptance'),
        trial=trial.model_dump(mode='json') if trial else None, counters=item,
        cleanup=cleanup, owned_sandboxes_stopped=stopped, owned_sandboxes_total=len(ownership),
        release_gate_passed=False, model_promotion='unverified', errors=errors, artifact_sha256=hashes,
    ))
    print(json.dumps(dict(outcome=str(output), sha256=digest(output), classification=classification,
                          cleanup=cleanup, counters=item, errors=errors)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seal', action='store_true')
    if parser.parse_args().seal:
        seal()
    else:
        print(json.dumps(observe()[0]))
