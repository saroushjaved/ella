from __future__ import annotations

import json

import pytest

from localforge.benchmarks.telemetry import collect_event_measurements, measure_events


def event(kind, *, attempt='attempt1', **payload):
    return {'event_type': kind, 'attempt_id': attempt, 'payload_json': json.dumps(payload)}


def covered():
    return [event('runtime_timing', measurement='inference_queue_ms', duration_ms=7),
        *(event('local_model_usage', role='worker') for _ in range(4)),
        event('model_exchange_summary', role='worker', responses=4, malformed=1, truncated=1, exchanges=4),
        event('sandbox_requested', run_id='sandbox1'),
        event('sandbox_stopped', run_id='sandbox1', cold_start_ms=125)]


def test_complete_safe_counters_export_exact_measured_values():
    result = measure_events(covered())
    assert result.model_dump(include={'inference_queue_ms', 'sandbox_cold_start_ms',
        'malformed_output_rate', 'truncated_output_rate'}) == {'inference_queue_ms': 7, 'sandbox_cold_start_ms': 125,
                                  'malformed_output_rate': 0.25, 'truncated_output_rate': 0.25}


def test_missing_old_or_interrupted_instrumentation_is_not_zero():
    assert all(value is None for value in measure_events([]).model_dump(
        exclude={'schema_version', 'host_resource_samples'}).values())
    events = covered()
    events.pop(5)  # No final model audit summary after interruption.
    result = measure_events(events)
    assert result.malformed_output_rate is None and result.inference_queue_ms is None
    assert result.sandbox_cold_start_ms == 125
    assert measure_events([event('sandbox_requested', run_id='unfinished')]).sandbox_cold_start_ms is None
    events = covered()
    events[1] = event('local_model_usage')  # Old-schema usage lacks role binding.
    assert measure_events(events).malformed_output_rate is None


@pytest.mark.parametrize('field,value', [('responses', True), ('malformed', 5), ('truncated', -1),
                                       ('exchanges', 3), ('responses', None)])
def test_invalid_counters_refuse_output_rates_and_queue(field, value):
    events = covered()
    payload = json.loads(events[5]['payload_json'])
    payload[field] = value
    events[5]['payload_json'] = json.dumps(payload)
    result = measure_events(events)
    assert result.malformed_output_rate is result.truncated_output_rate is result.inference_queue_ms is None


def test_duplicate_audits_and_wrong_attempt_cannot_balance_global_counts():
    events = covered()
    assert measure_events(events + [events[5]]).malformed_output_rate is None
    events[1] = event('local_model_usage', attempt='other', role='worker')
    assert measure_events(events).malformed_output_rate is None


@pytest.mark.parametrize('kind,value', [('runtime_timing', True), ('sandbox_stopped', None),
                                       ('sandbox_stopped', -1)])
def test_missing_or_invalid_durations_are_unavailable(kind, value):
    events = covered()
    if kind == 'runtime_timing':
        events[0] = event(kind, measurement='inference_queue_ms', duration_ms=value)
        assert measure_events(events).inference_queue_ms is None
    else:
        events[-1] = event(kind, run_id='sandbox1', cold_start_ms=value)
        assert measure_events(events).sandbox_cold_start_ms is None


def test_sandbox_mismatch_duplicate_or_interruption_refuses_start_measurement():
    events = covered()
    assert measure_events(events + [events[-1]]).sandbox_cold_start_ms is None
    events[-1] = event('sandbox_stopped', run_id='other', cold_start_ms=123)
    assert measure_events(events).sandbox_cold_start_ms is None


def test_sql_collection_is_paginated_scoped_and_never_reads_transcript_files():
    class Database:
        def __init__(self):
            self.calls = []

        def fetch_all(self, query, params):
            self.calls.append((query, params))
            if len(self.calls) == 1:
                return [dict(item, sequence=index + 1) for index, item in enumerate(covered())]
            return []

    database = Database()
    assert collect_event_measurements(database, 'project1').inference_queue_ms == 7
    assert [params for _, params in database.calls] == [('project1', 0), ('project1', 8)]
    assert all('project_id=?' in query and 'LIMIT 1000' in query for query, _ in database.calls)
