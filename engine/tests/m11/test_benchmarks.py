from __future__ import annotations

import ast
import asyncio
import hashlib
import json
from pathlib import Path
from uuid import uuid4

import pytest

from localforge.benchmarks.catalog import MANIFEST_HASHES, load_project, manifest_hash
from localforge.benchmarks.harness import (
    BenchmarkHarness,
    Configuration,
    LiveExecutor,
    PrerequisiteBlocked,
    TrialMetrics,
    implementation_hash,
    matrix,
)
from localforge.security import path_is_within_scope


@pytest.mark.parametrize('name,count', [('expense_cli', 5), ('url_shortener', 10), ('job_service', 18)])
def test_frozen_projects_have_stable_canonical_ids_and_protected_contracts(name, count):
    first, second = load_project(name), load_project(name)
    assert first == second and len(first.plan.tasks) == count
    assert len(set(first.canonical_task_ids)) == count
    assert all(identifier.version == 4 for identifier in first.canonical_task_ids)
    assert manifest_hash(first) == manifest_hash(second)
    assert len(first.check_profile().command_ids) == count + 3
    for path, text in first.initial_files.items():
        if path.endswith('.py'):
            ast.parse(text)  # Compile structure only; never execute fixture code on the host.
        assert all(not path_is_within_scope(path, task.write_scope) for task in first.plan.tasks)


def test_catalog_rejects_unknown_and_tampered_manifests(monkeypatch):
    with pytest.raises(ValueError, match='unknown_benchmark'):
        load_project('../escape')
    monkeypatch.setitem(MANIFEST_HASHES, 'expense_cli', '0' * 64)
    with pytest.raises(ValueError, match='benchmark_manifest_changed'):
        load_project('expense_cli')


def test_matrix_has_three_repetitions_per_project_configuration_and_only_qualified_slots():
    selections = matrix()
    assert len(selections) == 72
    assert {configuration.workers for _, configuration, _ in selections} == {1, 2}
    assert {configuration.slots for _, configuration, _ in selections} == {1}
    assert {configuration.reviewer for _, configuration, _ in selections} == {False, True}
    assert {configuration.supervisor for _, configuration, _ in selections} == {False, True}
    assert len(matrix(two_slots_qualified=True)) == 108
    for repetitions in (0, 1, 2, True, 101):
        with pytest.raises(ValueError):
            matrix(repetitions=repetitions)


def simulated(spec, *, success=True):
    return TrialMetrics(execution='simulated', acceptance_success=success,
        canonical_task_ids=spec.canonical_task_ids, canonical_count=len(spec.plan.tasks),
        locally_completed=len(spec.plan.tasks), attempts=len(spec.plan.tasks), attempts_per_task=1.0,
        supervisor_calls=0, verification_failures=0, integration_failures=0)


def selection():
    return ('expense_cli', Configuration(workers=1, reviewer=True, supervisor=False), 1)


@pytest.mark.parametrize('timeout', [0, -1, 7201, True, 1.5])
def test_diagnostic_deadline_cannot_expand_or_disable_policy(tmp_path, timeout):
    with pytest.raises(ValueError, match='benchmark_timeout_outside_policy'):
        LiveExecutor(assets_root=tmp_path, timeout_seconds=timeout)


def test_trial_deadline_is_part_of_comparison_provenance(tmp_path):
    short = LiveExecutor(assets_root=tmp_path, timeout_seconds=300)
    normal = LiveExecutor(assets_root=tmp_path, timeout_seconds=7200)
    assert short.settings_sha256 != normal.settings_sha256
    assert short.executor_sha256 == normal.executor_sha256


def test_completed_repetition_is_never_reexecuted_and_simulation_never_passes_release(tmp_path, capsys):
    calls = []

    async def execute(spec, config, directory, record, checkpoint):
        calls.append(record.operation_id)
        return simulated(spec)

    harness = BenchmarkHarness(root=tmp_path / 'suite', executor=execute, execution='simulated')
    first = asyncio.run(harness.run([selection()]))
    directory = harness.journal.directory(*selection())
    before = (directory / 'record.json').read_bytes()
    second = asyncio.run(harness.run([selection()]))
    assert first == second and len(calls) == 1
    assert (directory / 'record.json').read_bytes() == before
    summary = harness.summary([selection()])
    assert summary['completed'] == 1 and not summary['release_gate_passed']
    assert not summary['blocked'] and not summary['pending']
    assert all(json.loads(line) for line in capsys.readouterr().out.splitlines())


def test_interruption_preserves_checkpoint_and_same_operation_for_resume(tmp_path):
    calls = []

    async def execute(spec, config, directory, record, checkpoint):
        calls.append(record.operation_id)
        checkpoint(record.model_copy(update={'stage': 'seeded'}))
        if len(calls) == 1:
            raise RuntimeError('Injected conductor interruption')
        assert record.stage == 'seeded'
        return simulated(spec)

    harness = BenchmarkHarness(root=tmp_path / 'suite', executor=execute, execution='simulated')
    with pytest.raises(RuntimeError):
        asyncio.run(harness.run([selection()]))
    assert harness.summary([selection()])['pending']
    asyncio.run(harness.run([selection()]))
    assert calls[0] == calls[1]


def test_prerequisite_failure_keeps_checkpoint_and_can_retry_without_repeating_completed(tmp_path):
    attempts = []

    async def execute(spec, config, directory, record, checkpoint):
        attempts.append(record.operation_id)
        if len(attempts) == 1:
            checkpoint(record.model_copy(update={'stage': 'seeded'}))
            raise PrerequisiteBlocked('offline_benchmark_environment_missing')
        assert record.stage == 'seeded'
        return simulated(spec)

    harness = BenchmarkHarness(root=tmp_path / 'suite', executor=execute, execution='simulated')
    records = asyncio.run(harness.run([selection()]))
    assert records[0].status == 'blocked' and records[0].stage == 'seeded'
    assert harness.summary([selection()])['blocked'][0]['reason'] == 'offline_benchmark_environment_missing'
    asyncio.run(harness.run([selection()]))
    assert attempts[0] == attempts[1]


def test_bad_result_identity_and_execution_fail_closed(tmp_path):
    async def execute(spec, config, directory, record, checkpoint):
        return simulated(spec).model_copy(update={'canonical_task_ids': tuple(uuid4() for _ in spec.plan.tasks)})

    harness = BenchmarkHarness(root=tmp_path / 'suite', executor=execute, execution='simulated')
    assert asyncio.run(harness.run([selection()]))[0].reason == 'benchmark_result_identity_mismatch'
    with pytest.raises(ValueError, match='benchmark_resume_identity_mismatch'):
        BenchmarkHarness(root=tmp_path / 'suite', executor=execute, execution='live').summary([selection()])


def test_changed_record_configuration_and_fixture_refuse_resume(tmp_path):
    harness = BenchmarkHarness(root=tmp_path / 'suite', executor=None, execution='simulated')
    _, directory, record = harness.journal.read_or_create(*selection(), 'simulated')
    harness.journal.write(directory, record.model_copy(update={'fixture_hash': '0' * 64}))
    with pytest.raises(ValueError, match='benchmark_resume_identity_mismatch'):
        harness.summary([selection()])


def test_summary_does_not_create_missing_repetitions(tmp_path):
    harness = BenchmarkHarness(root=tmp_path / 'suite', executor=None, execution='simulated')
    before = tuple(harness.journal.root.iterdir())
    summary = harness.summary(matrix())
    assert len(summary['pending']) == 72 and summary['completed'] == 0
    assert tuple(harness.journal.root.iterdir()) == before


def test_empty_unknown_list_cannot_disguise_missing_live_measurements(tmp_path):
    async def execute(spec, config, directory, record, checkpoint):
        return simulated(spec).model_copy(update={'execution': 'live', 'unavailable_measurements': ()})

    harness = BenchmarkHarness(root=tmp_path / 'suite', executor=execute, execution='live')
    asyncio.run(harness.run(matrix()))
    summary = harness.summary(matrix())
    assert summary['completed'] == 72 and not summary['release_gate_passed']


def test_live_preflight_blocks_missing_environment_unqualified_slots_and_cloud_opt_in(tmp_path):
    executor = LiveExecutor(assets_root=tmp_path)
    with pytest.raises(PrerequisiteBlocked, match='offline_benchmark_environment_missing'):
        executor.preflight(load_project('url_shortener'), selection()[1])
    with pytest.raises(PrerequisiteBlocked, match='two_slots_unqualified'):
        executor.preflight(load_project('expense_cli'), Configuration(workers=2, slots=2, reviewer=True, supervisor=False))
    with pytest.raises(PrerequisiteBlocked, match='supervisor_measurements_not_enabled'):
        executor.preflight(load_project('expense_cli'), Configuration(workers=1, reviewer=True, supervisor=True))


def test_frozen_fixture_seed_is_clean_git_and_never_executes_project_code(tmp_path):
    spec = load_project('expense_cli')
    LiveExecutor.seed(spec, tmp_path)
    manager = __import__('localforge.repository.manager', fromlist=['RepositoryManager']).RepositoryManager(
        tmp_path / 'repo', tmp_path / 'read-admission')
    admission = manager.admit(create_repo=False, integration_ref='refs/localforge/inspection')
    assert admission.initial_sha != '0' * 40
    for name, text in spec.initial_files.items():
        assert (tmp_path / 'repo' / name).read_text(encoding='utf-8') == text
    with pytest.raises(PrerequisiteBlocked, match='fixture_preparation_incomplete'):
        LiveExecutor.seed(spec, tmp_path)


def test_packaged_fixture_hashes_match_frozen_files():
    root = Path(__file__).resolve().parents[2] / 'src/localforge/benchmarks/projects'
    for name, expected in MANIFEST_HASHES.items():
        assert hashlib.sha256((root / (name + '.json')).read_bytes()).hexdigest() == expected


def test_implementation_fingerprint_is_stable_and_detects_changed_source(tmp_path):
    (tmp_path / 'worker.py').write_text('a = 1\n')
    first = implementation_hash(tmp_path)
    assert first == implementation_hash(tmp_path)
    (tmp_path / 'worker.py').write_text('a = 2\n')
    assert first != implementation_hash(tmp_path)


def test_completion_keeps_durable_executor_checkpoint_instead_of_old_snapshot(tmp_path):
    async def execute(spec, config, directory, record, checkpoint):
        checkpoint(record.model_copy(update={'executor_sha256': 'a' * 64, 'settings_sha256': 'b' * 64,
                                             'stage': 'running'}))
        return simulated(spec).model_copy(update={'executor_sha256': 'a' * 64, 'settings_sha256': 'b' * 64})

    harness = BenchmarkHarness(root=tmp_path / 'suite', executor=execute, execution='simulated')
    record = asyncio.run(harness.run([selection()]))[0]
    assert record.executor_sha256 == record.result.executor_sha256 == 'a' * 64
    assert record.settings_sha256 == record.result.settings_sha256 == 'b' * 64


def test_live_resume_refuses_changed_implementation_before_side_effects(tmp_path):
    executor = LiveExecutor(assets_root=tmp_path)
    harness = BenchmarkHarness(root=tmp_path / 'suite', executor=executor, execution='live')
    _, directory, record = harness.journal.read_or_create(*selection(), 'live')
    harness.journal.write(directory, record.model_copy(update={'stage': 'seeded', 'executor_sha256': '0' * 64}))
    records = asyncio.run(harness.run([selection()]))
    assert records[0].reason == 'benchmark_executor_or_settings_changed'
    assert not (directory / 'repo').exists() and not (directory / 'state').exists()


@pytest.mark.parametrize('fault', [None, 'failed_recovery', 'mixed_executor', 'mixed_settings', 'partial_matrix',
                                'comparison_failure', 'no_successful_project'])
def test_release_gate_requires_measured_success_and_uniform_comparison_provenance(tmp_path, fault, monkeypatch):
    # Operational validation has its own raw-evidence tests. Quality trials do
    # not need to be cancelled in order to report a completed comparison.
    monkeypatch.setattr('localforge.benchmarks.harness.operational_qualification',
        lambda *args, **kwargs: {'passed': fault != 'failed_recovery',
                                'reason': 'operational_qualification_invalid' if fault == 'failed_recovery' else None})
    async def execute(spec, config, directory, record, checkpoint):
        return simulated(spec, success=not (
            (fault == 'comparison_failure' and not config.reviewer) or
            (fault == 'no_successful_project' and spec.benchmark_id == 'job_service')
        )).model_copy(update={'execution': 'live', 'executor_sha256':
            'b' * 64 if fault == 'mixed_executor' and record.repetition == 2 else 'a' * 64,
            'settings_sha256': 'b' * 64 if fault == 'mixed_settings' and record.repetition == 2 else 'a' * 64,
            'inference_queue_ms': 0, 'sandbox_cold_start_ms': 100,
            'malformed_output_rate': 0.0, 'truncated_output_rate': 0.0,
            'peak_vram_mib': 4000, 'peak_ram_bytes': 8000, 'peak_cpu_percent': 25.0,
            'local_output_tokens_per_second': 40.0, 'verification_command_ms': 10})

    selections = matrix() if fault != 'partial_matrix' else (selection(),)
    harness = BenchmarkHarness(root=tmp_path / 'suite', executor=execute, execution='live')
    asyncio.run(harness.run(selections))
    summary = harness.summary(selections)
    assert summary['release_gate_passed'] is (fault in {None, 'comparison_failure'})
    if fault in {'comparison_failure', 'no_successful_project'}:
        assert summary['comparison_complete']
        assert summary['successful_trials'] < 72


def test_per_trial_booleans_cannot_replace_missing_operational_qualification(tmp_path):
    harness = BenchmarkHarness(root=tmp_path, executor=None, execution='live')
    summary = harness.summary(matrix())
    assert summary['operational_qualification'] == {
        'passed': False, 'reason': 'operational_qualification_missing'}
    assert 'operational_qualification_missing' in summary['release_blockers']
