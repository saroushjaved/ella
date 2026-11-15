"""Complete private timing survives public report bounds and SQL/event overlap."""
from __future__ import annotations

import json
from uuid import uuid4

import pytest

from localforge.benchmarks.catalog import load_project
from localforge.benchmarks.harness import metrics_from_report
from localforge.benchmarks.telemetry import collect_verification_duration
from tests.m10.test_reports import HASH, NOW, SHA, _attempt, _event

pytest_plugins = ('tests.m10.test_reports',)


def sql_run(store, attempt, commands):
    run_id = uuid4()
    with store.database.transaction() as transaction:
        transaction.execute('INSERT INTO verification_runs VALUES (?,?,?,?,?,?,?,?,?,?)',
            (str(run_id), str(attempt.id), None, SHA, HASH, HASH, 'pass',
             json.dumps(commands), '[]', NOW.isoformat()))
    return run_id


def command(duration):
    return {'command_id': 'pytest', 'status': 'pass', 'exit_code': 0, 'duration_ms': duration}


def export(report, **kwargs):
    return metrics_from_report(report, load_project('expense_cli'), context_compactions=0,
        report_hash='a' * 64, report_path='reports/timing.json', **kwargs)


def test_large_report_uses_complete_scoped_durable_timings_without_double_counting(state):
    store, project, task, reports = state
    attempt = _attempt(store, task)
    run_id = sql_run(store, attempt, [command(7)])
    # SQL is authoritative when the same runtime run also appears as an event.
    _event(store, project, 'verification_completed', attempt=attempt, run_id=str(run_id),
        status='pass', commands=[command(999)])
    for _ in range(110):
        _event(store, project, 'verification_completed', attempt=attempt,
            run_id=str(uuid4()), status='pass', commands=[command(2)])
    other = project.model_copy(update={'id': uuid4()})
    store.create_project(other)
    _event(store, other, 'verification_completed', run_id=str(uuid4()), commands=[command(None)])
    report = reports.status(project.id)
    assert report.omitted_details['verification_results'] > 0
    assert export(report).verification_command_ms is None
    duration = collect_verification_duration(store.database, project.id)
    metrics = export(report, verification_command_ms=duration)
    assert duration == metrics.verification_command_ms == 227
    assert 'verification_command_ms' not in metrics.unavailable_measurements
    # Public response bounds are preserved; no omitted details are reinserted.
    assert len(report.verification_results) <= 100


@pytest.mark.parametrize('duration', [None, True, -1, 1.5, '3'])
def test_missing_or_invalid_private_durations_stay_unavailable(state, duration):
    store, project, task, _ = state
    sql_run(store, _attempt(store, task), [command(duration)])
    assert collect_verification_duration(store.database, project.id) is None


@pytest.mark.parametrize('commands', [[], [command(2**63 - 1), command(1)]])
def test_empty_or_overflowing_measurement_is_not_zero(state, commands):
    store, project, task, _ = state
    sql_run(store, _attempt(store, task), commands)
    assert collect_verification_duration(store.database, project.id) is None


@pytest.mark.parametrize('second_duration,expected', [(3, 3), (4, None)])
def test_event_only_duplicates_are_deduplicated_or_rejected_on_conflict(state, second_duration, expected):
    store, project, task, _ = state
    attempt = _attempt(store, task)
    run_id = str(uuid4())
    for duration in (3, second_duration):
        _event(store, project, 'verification_completed', attempt=attempt,
            run_id=run_id, status='pass', commands=[command(duration)])
    assert collect_verification_duration(store.database, project.id) == expected


def test_zero_is_measured_but_missing_data_does_not_fall_back_to_public_detail(state):
    store, project, task, reports = state
    assert collect_verification_duration(store.database, project.id) is None
    sql_run(store, _attempt(store, task), [command(0)])
    report = reports.status(project.id)
    assert collect_verification_duration(store.database, project.id) == 0
    assert export(report, verification_command_ms=0).verification_command_ms == 0
    assert export(report, verification_command_ms=None).verification_command_ms is None


@pytest.mark.parametrize('run_id', [None, 'invalid', 'a' * 32])
def test_unbound_runtime_measurement_is_unavailable(state, run_id):
    store, project, task, _ = state
    _event(store, project, 'verification_completed', attempt=_attempt(store, task),
        run_id=run_id, commands=[command(1)])
    assert collect_verification_duration(store.database, project.id) is None
