from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from localforge.benchmarks import harness as module
from localforge.benchmarks.harness import BenchmarkHarness, LiveExecutor, matrix
from localforge.benchmarks.preflight import (
    NativePreflightFailed,
    _fixture,
    verify_native_prerequisite,
)
from tests.m11.test_benchmarks import selection


def test_native_failure_precedes_seed_model_and_project_and_stops_suite(tmp_path, monkeypatch):
    calls = []

    async def unavailable(**kwargs):
        calls.append(kwargs['directory'])
        raise NativePreflightFailed('blocked runner')

    monkeypatch.setattr(module, 'verify_native_prerequisite', unavailable)
    executor = LiveExecutor(assets_root=tmp_path)
    monkeypatch.setattr(executor, 'preflight', lambda *args: None)
    monkeypatch.setattr(executor, 'seed', lambda *args: pytest.fail('seeded before native readiness'))
    suite = BenchmarkHarness(root=tmp_path / 'suite', executor=executor, execution='live')
    records = asyncio.run(suite.run(matrix()))
    assert len(records) == len(calls) == 1
    assert records[0].stage == 'new'
    assert records[0].reason == 'native_prerequisite_failed'
    assert not (calls[0] / 'repo').exists() and not (calls[0] / 'state').exists()
    assert executor.shared.server is None
    summary = suite.summary(matrix())
    assert len(summary['blocked']) == 1 and len(summary['pending']) == 71


def test_native_preflight_retries_fresh_on_resume(tmp_path, monkeypatch):
    calls = []

    async def unavailable(**kwargs):
        calls.append(kwargs['directory'])
        raise NativePreflightFailed('blocked runner')

    monkeypatch.setattr(module, 'verify_native_prerequisite', unavailable)
    executor = LiveExecutor(assets_root=tmp_path)
    monkeypatch.setattr(executor, 'preflight', lambda *args: None)
    suite = BenchmarkHarness(root=tmp_path / 'suite', executor=executor, execution='live')
    first, = asyncio.run(suite.run([selection()]))
    second, = asyncio.run(suite.run([selection()]))
    assert len(calls) == 2 and first.operation_id == second.operation_id


def test_missing_manifest_records_private_failure_without_loading_model(tmp_path):
    executor = LiveExecutor(assets_root=tmp_path)
    spec = module.load_project('expense_cli')
    with pytest.raises(NativePreflightFailed):
        asyncio.run(verify_native_prerequisite(shared=executor.shared, spec=spec,
            directory=tmp_path / 'trial', executor_sha256=executor.executor_sha256,
            settings_sha256=executor.settings_sha256))
    paths = list((tmp_path / 'trial/native-preflight').glob('*/result.json'))
    assert len(paths) == 1
    record = json.loads(paths[0].read_bytes())
    assert record['status'] == 'failed' and record['model_started'] is False
    assert record['executor_sha256'] == executor.executor_sha256
    assert executor.shared.server is None


def test_native_probe_uses_fixed_fixture_and_git_free_snapshot(tmp_path_factory):
    root = tmp_path_factory.mktemp('p')
    snapshot = _fixture(root, ('sqlite3',))
    assert [entry.path for entry in snapshot.entries] == ['test_runtime.py']
    assert not (Path(snapshot.root_path) / '.git').exists()
    assert 'sqlite3' in (Path(snapshot.root_path) / 'test_runtime.py').read_text()
    assert snapshot.source_revision != '0' * 40
