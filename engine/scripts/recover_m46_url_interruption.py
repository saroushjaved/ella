"""Settle the abandoned, expired M46 URL diagnostic without restarting inference."""
import asyncio
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from localforge.benchmarks.catalog import load_project
from localforge.benchmarks.harness import BenchmarkHarness, Journal, TrialRecord, implementation_hash, matrix
from localforge.config import Settings
from localforge.conductor.control import ControlService
from localforge.conductor.owner_lock import StateRootOwner
from localforge.conductor.runtime import LocalRuntimeFactory
from localforge.persistence.sqlite import SQLiteStore
from localforge.persistence.store import StateStore

ROOT = Path(__file__).resolve().parents[1]


async def main():
    assert implementation_hash() == 'fc1e3d62c727e2d375abacdbc9ed530db7be8aad3d3cc192660ddab349cda851'
    cohort = ROOT / 'build/m46url1'
    trial_root = cohort / 'url_shortener/w1-s1-r1-a0/r001'
    record_path = trial_root / 'record.json'
    original = record_path.read_bytes()
    record = TrialRecord.model_validate_json(original)
    assert record.status == 'running' and record.result is None
    assert (datetime.now(UTC) - datetime.fromisoformat(record.started_at)).total_seconds() > 7200
    settings = Settings.from_toml(ROOT / 'docs/linux-executor-9b-qualification.toml')
    shared = LocalRuntimeFactory(ROOT, execution_backend='linux_docker', settings=settings,
        allow_unqualified_model_profile=True)
    state = trial_root / 'state'
    with StateRootOwner(cohort / 'suite-owner'), StateRootOwner(state) as owner:
        before = ROOT / 'logs/m11-v46-url-before-recovery-record-20261104.json'
        with before.open('xb') as output:
            output.write(original)
        snapshot = ROOT / 'logs/m11-v46-url-before-recovery-state-20261104.sqlite3'
        with snapshot.open('xb'):
            pass
        source = sqlite3.connect((state / 'localforge.sqlite3').resolve().as_uri() + '?mode=ro', uri=True)
        destination = sqlite3.connect(snapshot)
        try:
            source.backup(destination)
        finally:
            destination.close()
            source.close()
        database = SQLiteStore(owner.state_root)
        try:
            control = ControlService(store=StateStore(database), owner=owner,
                runtime_factory=shared, settings=settings, profile=load_project('url_shortener').check_profile())
            project = control.store.get_project(record.project_id)
            runtime = shared(project, control)
            result = await runtime.recover(project)
            repeated = await runtime.recover(control.store.get_project(project.id))
            assert not repeated.interrupted_attempt_ids and not repeated.stopped_sandbox_ids
            assert shared.server is None
            await control.close()
            project = control.store.get_project(project.id)
            outcome = dict(status='recovered_interruption', inference_started=False,
                project_status=project.status.value, original_deadline_elapsed=True,
                result=result.model_dump(mode='json'), idempotent_repeat=True)
        finally:
            database.close()
        updated = record.model_copy(update={'status':'blocked', 'reason':'execution_interrupted'})
        Journal(cohort).write(trial_root, updated)
        harness = BenchmarkHarness(root=cohort, executor=None, execution='live',
            operations_evidence=ROOT / 'build/m46op-20261104-approved/qualification.json')
        with (cohort / 'summary.json').open('x', encoding='utf-8') as output:
            json.dump(harness.summary(matrix()), output, indent=2)
    await shared.close()
    with (ROOT / 'logs/m11-v46-url-interruption-recovery-20261104.json').open('x', encoding='utf-8') as output:
        json.dump(outcome, output, indent=2)
    print(json.dumps(outcome, indent=2))


if __name__ == '__main__':
    asyncio.run(main())
