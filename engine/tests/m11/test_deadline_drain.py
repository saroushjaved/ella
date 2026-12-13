"""A bounded benchmark drains its owned job and persists a resumable pause."""

from __future__ import annotations

import asyncio
import sqlite3

from localforge.benchmarks import harness as module
from localforge.benchmarks.harness import BenchmarkHarness, LiveExecutor
from localforge.models import CancellationToken
from tests.m11.test_benchmarks import selection


def test_deadline_drains_before_conductor_disappears_and_persists_paused(tmp_path_factory, monkeypatch):
    # Native Git admission adds UUID worktree components; keep the fixture short
    # so the test reaches deadline/drain behavior on Windows.
    tmp_path = tmp_path_factory.mktemp('d')
    class Sampler:
        def __init__(self, sink):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

    monkeypatch.setattr(module, 'ResourceSampler', Sampler)
    async def native_ready(**kwargs):
        pass
    monkeypatch.setattr(module, 'verify_native_prerequisite', native_ready)

    async def exercise():
        started, drained = asyncio.Event(), asyncio.Event()

        class Conductor:
            logical_workers = 1
            _cancel = CancellationToken()

            def prepare(self, task):
                return task

            async def run_one(self, project_id, task):
                started.set()
                await self._cancel.wait()
                drained.set()

        class Runtime:
            conductor = Conductor()

            async def ready(self):
                pass

            async def recover(self, project):
                pass

        executor = LiveExecutor(assets_root=tmp_path, timeout_seconds=1)
        executor.shared = lambda project, control: Runtime()
        monkeypatch.setattr(executor, 'preflight', lambda *args: None)
        suite = BenchmarkHarness(root=tmp_path / 'suite', executor=executor, execution='simulated')
        record, = await suite.run([selection()])
        assert started.is_set() and drained.is_set()
        assert record.status == 'blocked' and record.reason == 'benchmark_timeout'
        path = suite.journal.directory(*selection()) / 'state/localforge.sqlite3'
        with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as database:
            assert database.execute('SELECT status FROM projects').fetchone() == ('paused',)
            assert database.execute('SELECT count(*) FROM model_calls').fetchone() == (0,)

    asyncio.run(exercise())
