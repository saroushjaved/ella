"""One conductor cancellation fence must work in threaded integration trials."""

from __future__ import annotations

import asyncio
import threading
from types import SimpleNamespace

import pytest

from localforge.models import CancellationToken
from localforge.models.protocol import await_with_cancel
from localforge.sandbox.windows import WindowsSandbox


def test_token_survives_worker_loop_then_threaded_trial_loop() -> None:
    token = CancellationToken()

    async def operation():
        await asyncio.sleep(0.01)
        return 'verified'

    async def use_token():
        return await await_with_cancel(operation(), cancel=token, timeout_seconds=2)

    async def conductor():
        assert await use_token() == 'verified'
        assert await asyncio.to_thread(lambda: asyncio.run(use_token())) == 'verified'
        assert not token.cancelled

    asyncio.run(conductor())


def test_cancellation_wakes_worker_and_trial_waiters_from_another_thread() -> None:
    token = CancellationToken()
    trial_ready = threading.Event()

    async def trial():
        waiter = asyncio.create_task(token.wait())
        await asyncio.sleep(0)
        trial_ready.set()
        return await asyncio.wait_for(waiter, timeout=5)

    async def conductor():
        worker_waiter = asyncio.create_task(token.wait())
        trial_task = asyncio.create_task(asyncio.to_thread(lambda: asyncio.run(trial(), debug=True)))
        try:
            assert await asyncio.to_thread(trial_ready.wait, 5)
            await asyncio.to_thread(token.cancel, 'operator stop')
            token.cancel('later reason')
            assert await asyncio.wait_for(worker_waiter, 5) == 'operator stop'
            assert await asyncio.wait_for(trial_task, 5) == 'operator stop'
            assert token.reason == 'operator stop'
            assert await token.wait() == 'operator stop'
        finally:
            token.cancel('test cleanup')
            await asyncio.gather(worker_waiter, trial_task, return_exceptions=True)

    asyncio.run(conductor())


def test_trial_adapter_keeps_a_successful_result_with_a_previously_used_token() -> None:
    token = CancellationToken()
    result = object()
    stops = []
    adapter = SimpleNamespace(
        _run_blocking=lambda request, cancel: result,
        _stop_owned=lambda: stops.append(True),
    )

    async def bind_worker_token():
        waiter = asyncio.create_task(token.wait())
        await asyncio.sleep(0)
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter

    asyncio.run(bind_worker_token())
    returned = asyncio.run(WindowsSandbox.run(adapter, object(), cancel=token))
    assert returned is result
    assert not stops
    assert not token.cancelled
