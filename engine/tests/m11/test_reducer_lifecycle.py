"""Completed conductor jobs must leave no idle state-reducer task behind."""

from __future__ import annotations

import asyncio
import gc
from pathlib import Path
from weakref import ref

import pytest

from localforge.conductor.service import Conductor
from localforge.domain.project import ProjectStatus
from tests.m10.test_control import _Runtime, _freeze, _request, control

__all__ = ['control']


def _conductor(*, store=None, root=None):
    # No provider, verifier or repository operation participates in reducer tests.
    return Conductor(store=store, manager=None, verifier=None, profile=None,
        provider_factory=lambda *args: None, trial_verifier=lambda *args: None,
        tool_executor=None, state_root=root or Path.cwd())


def test_completed_reduction_releases_conductor_without_pending_task_warning():
    async def scenario():
        loop = asyncio.get_running_loop()
        errors = []
        previous_handler = loop.get_exception_handler()
        loop.set_exception_handler(lambda _loop, context: errors.append(context))
        try:
            conductor = _conductor()
            assert await conductor._reduce(lambda: 7) == 7
            reference = ref(conductor)
            del conductor
            gc.collect()
            await asyncio.sleep(0)
            assert reference() is None
            assert errors == []
        finally:
            loop.set_exception_handler(previous_handler)

    asyncio.run(scenario())


def test_reducer_preserves_fifo_failure_cancellation_and_later_batches():
    async def scenario():
        conductor = _conductor()
        applied = []

        def change(value):
            applied.append(value)
            return value

        def fail():
            raise ValueError('rejected transition')

        first = asyncio.create_task(conductor._reduce(lambda: change(1)))
        cancelled = asyncio.create_task(conductor._reduce(lambda: change(2)))
        failed = asyncio.create_task(conductor._reduce(fail))
        last = asyncio.create_task(conductor._reduce(lambda: change(3)))
        # All callers enqueue before the reducer runs. Cancel one queued caller.
        asyncio.get_running_loop().call_soon(cancelled.cancel)
        outcomes = await asyncio.gather(first, cancelled, failed, last, return_exceptions=True)
        assert outcomes[0] == 1 and outcomes[3] == 3
        assert isinstance(outcomes[1], asyncio.CancelledError)
        assert isinstance(outcomes[2], ValueError)
        assert applied == [1, 3]
        assert conductor._reducer_task.done()

        assert await conductor._reduce(lambda: change(4)) == 4
        assert applied == [1, 3, 4]
        assert conductor._reducer_task.done()

    asyncio.run(scenario())


@pytest.mark.parametrize('ending', ['success', 'failure', 'shutdown'])
def test_control_job_releases_reducer_before_database_close(control, ending):
    service, store, _, _ = control

    async def scenario():
        frozen = await _freeze(control)
        started = asyncio.Event()
        runtime = _Runtime(service)
        conductor = _conductor(store=store, root=service.root)
        runtime.conductor = conductor
        conductor.prepare = lambda task: task

        async def ready():
            await conductor._reduce(lambda: None)
            if ending == 'failure':
                raise RuntimeError('ready failed after a transition')

        async def run_one(project_id, task):
            started.set()
            if ending == 'shutdown':
                await conductor._cancel.wait()
                await conductor._reduce(lambda: None)
                return

            def integrate():
                with store.database.transaction() as tx:
                    tx.execute("UPDATE tasks SET status='integrated',integrated_sha=?,version=version+1 WHERE id=?",
                        (task.base_sha, str(task.id)))
            await conductor._reduce(integrate)

        runtime.ready = ready
        conductor.run_one = run_one
        service.runtime_factory = lambda project, owner: runtime
        request = _request('run', project=frozen.project_id, version=1)
        assert (await service.handle(request)).status == 'accepted'
        if ending == 'shutdown':
            await asyncio.wait_for(started.wait(), timeout=5)
            await service.close()
        else:
            await service._jobs[frozen.project_id]
            await service.close()
        assert conductor._reducer_task.done()
        assert frozen.project_id not in service._conductors
        expected = {'success': ProjectStatus.SUCCEEDED, 'failure': ProjectStatus.READY,
                    'shutdown': ProjectStatus.PAUSED}[ending]
        assert store.get_project(frozen.project_id).status is expected
        assert not any(task.get_coro().__qualname__ == 'Conductor._reducer_loop'
                       for task in asyncio.all_tasks())

    asyncio.run(scenario())
