"""Threaded integration shares the owning loop's single guest admission slot."""

from __future__ import annotations

import asyncio
import threading
from uuid import uuid4

import pytest

from localforge.conductor.feedback import IntegrationCheckFailed
from localforge.domain.task import TaskStatus
from localforge.models import ScriptedInferenceProvider
from localforge.tools.workspace import scan_workspace
from tests.m10.test_runtime import _runtime
from tests.m11.test_repair_context import action

pytest_plugins = ('tests.m10.test_runtime',)


@pytest.mark.parametrize('reject', [False, True], ids=['published', 'rejected'])
def test_worker_check_admission_waits_until_threaded_integration_drains(project_state, fake_guest, reject):
    state = project_state
    task = state.task.model_copy(update={'id': uuid4(), 'status': TaskStatus.PENDING,
        'integrated_sha': None, 'version': 0, 'active_attempt_id': None})
    state.store.create_task(task)
    conductor = _runtime(state).conductor
    prepared = conductor.prepare(task)
    conductor.provider_factory = lambda _task, _attempt: ScriptedInferenceProvider([
        action('tool', name='apply_patch', arguments={
            'expected_source_hash': scan_workspace(prepared.worker_root).source_hash,
            'edits': [{'operation': 'create', 'path': 'src/cli.py', 'content': 'VALUE = 42\n'}]}),
        action('tool', name='run_check', arguments={'command_id': 'pytest'}),
        action('tool', name='run_check', arguments={'command_id': 'compileall'}),
        action('tool', name='run_check', arguments={'command_id': 'ruff'}),
        action('complete', summary='Created module', changed_paths=['src/cli.py'],
               requested_check_ids=['compileall', 'pytest', 'ruff'], risks=[]),
    ])
    original = conductor.trial_verifier
    finished, queued = threading.Event(), threading.Event()
    slot_observations, entered_after_drain, futures, thread_ids = [], [], [], []

    async def scenario():
        owner_loop = asyncio.get_running_loop()
        owner_thread = threading.get_ident()

        async def contender():
            queued.set()
            async with conductor._sandbox_slot:
                entered_after_drain.append(finished.is_set())

        def verify(trial):
            thread_ids.append(threading.get_ident())
            slot_observations.append(conductor._sandbox_slot.locked())
            futures.append(asyncio.run_coroutine_threadsafe(contender(), owner_loop))
            assert queued.wait(15), 'owning loop did not schedule the contending guest'
            try:
                attestation = original(trial)
                slot_observations.append(conductor._sandbox_slot.locked())
                if reject:
                    raise IntegrationCheckFailed(None)
                return attestation
            finally:
                finished.set()

        conductor.trial_verifier = verify
        report = await conductor.run_one(state.project.id, prepared)
        for future in futures:
            await asyncio.wait_for(asyncio.wrap_future(future), 15)
        assert thread_ids and all(identity != owner_thread for identity in thread_ids)
        assert slot_observations == [True, True]
        assert entered_after_drain == [True]
        assert not conductor._sandbox_slot.locked()
        assert (report is None) is reject

    asyncio.run(scenario())
    assert len(fake_guest.requests) == 5
    assert state.store.get_task(task.id).status is (TaskStatus.PENDING if reject else TaskStatus.INTEGRATED)
    assert state.store.database.fetch_one('SELECT count(*) FROM model_calls')[0] == 0
