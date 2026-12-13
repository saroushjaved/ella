"""Settle the fresh URL trial only after its recorded owner has disappeared."""
import asyncio
import os

from qualify_m46_url2 import CONFIG, COHORT, EVIDENCE, ROOT, SEALS, SOURCE, check_hash, exclusive, read, require, utc
from record_m46_url2 import DATABASE, JOURNAL, STATE, TRIAL, backup
from localforge.benchmarks.catalog import load_project
from localforge.benchmarks.harness import BenchmarkHarness, Journal, TrialRecord, implementation_hash, matrix
from localforge.conductor.control import ControlRequest, ControlService
from localforge.conductor.owner_lock import StateRootOwner
from localforge.conductor.runtime import LocalRuntimeFactory
from localforge.config import Settings
from localforge.persistence.sqlite import SQLiteStore
from localforge.persistence.store import StateStore
from uuid import uuid4


async def recover():
    inventory = sorted(EVIDENCE.glob('owner-*.json'))[-1]
    observed = read(inventory)
    from datetime import datetime
    require(not observed['owned_processes'] and
            0 <= (utc() - datetime.fromisoformat(observed['observed_utc'])).total_seconds() < 60,
            'fresh Windows inventory has not confirmed owner absence')
    require(implementation_hash() == SOURCE, 'source changed; automatic recovery unavailable')
    for name, pin in SEALS.items():
        check_hash(ROOT / name, pin)
    original = JOURNAL.read_bytes()
    record = TrialRecord.model_validate_json(original)
    require(record.status == 'running' and record.result is None, 'no abandoned running trial')
    output_path = EVIDENCE / 'interruption-recovery.json'
    require(not output_path.exists(), 'recovery record exists')
    settings = Settings.from_toml(CONFIG)
    shared = LocalRuntimeFactory(ROOT, execution_backend='linux_docker', settings=settings,
                                allow_unqualified_model_profile=True)
    outcome = dict(inventory=inventory.name, status='failed', model_calls=0)
    try:
        with StateRootOwner(COHORT / 'suite-owner'):
            with (EVIDENCE / 'interruption-original-journal.json').open('xb') as output:
                output.write(original)
                output.flush()
                os.fsync(output.fileno())
            for name in ('runner.stdout.txt', 'runner.stderr.txt'):
                source = EVIDENCE / name
                if source.is_file():
                    with (EVIDENCE / ('interruption-' + name)).open('xb') as output:
                        output.write(source.read_bytes())
            if DATABASE.exists():
                with StateRootOwner(STATE) as owner:
                    backup(EVIDENCE / 'interruption-original-state.sqlite3')
                    database = SQLiteStore(owner.state_root)
                    control = ControlService(store=StateStore(database), owner=owner, runtime_factory=shared,
                                             settings=settings, profile=load_project('url_shortener').check_profile())
                    try:
                        project = control.store.get_project(record.project_id)
                        if project is not None:
                            runtime = shared(project, control)
                            result = await runtime.recover(project)
                            outcome['recovery'] = result.model_dump(mode='json')
                            project = control.store.get_project(project.id)
                            if project.status.value in ('running', 'verifying', 'pausing'):
                                response = await control.handle(ControlRequest(operation_id=uuid4(), command='pause',
                                    project_id=project.id, expected_version=project.version))
                                outcome['pause'] = response.model_dump(mode='json')
                                require(response.status == 'completed', 'pause did not complete')
                            require(control.store.get_project(project.id).status.value not in
                                    ('running', 'verifying', 'pausing'), 'project still active')
                    finally:
                        try:
                            await control.close()
                        finally:
                            database.close()
            require(shared.server is None, 'recovery loaded a model')
            Journal(COHORT).write(TRIAL, record.model_copy(update={'status': 'blocked',
                                                                  'reason': 'execution_interrupted'}))
            summary = COHORT / 'summary.json'
            if not summary.exists():
                harness = BenchmarkHarness(root=COHORT, executor=None, execution='live')
                exclusive(summary, harness.summary(matrix()))
            outcome['status'] = 'recovered_interruption'
    except Exception as error:
        outcome['error'] = str(error)
        raise
    finally:
        try:
            await shared.close()
        finally:
            exclusive(output_path, outcome)


if __name__ == '__main__':
    asyncio.run(recover())
