from __future__ import annotations

import asyncio
import json
from uuid import uuid4

import pytest

from localforge.benchmarks.catalog import load_project
from localforge.benchmarks.harness import metrics_from_report
from localforge.conductor import service as service_module
from localforge.conductor.recovery_records import read_record
from localforge.conductor.runtime import LocalAuditRecord
from localforge.models import (
    AuditOutcome,
    CancellationToken,
    FinishReason,
    ModelExchangeAudit,
    ScriptedInferenceProvider,
    ScriptedResponse,
)
from localforge.models.protocol import (
    CompletionAction,
    MessageRole,
    ModelMessage,
    ModelRequest,
    ModelRole,
    model_hash,
)
from localforge.observability.reports import ReportService
from tests.m10.test_runtime import _runtime

pytest_plugins = ('tests.m10.test_runtime',)


@pytest.mark.parametrize('integration_state,expected', [
    ('rejected', 1), ('published', 0), ('preparing', 0), ('verifying', 0), ('ready', 0),
])
def test_export_counts_rejected_integrations_from_durable_report(project_state, integration_state, expected):
    store = project_state.store
    project = project_state.project
    task = project_state.task
    with store.database.transaction() as tx:
        tx.execute('INSERT INTO integrations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
            (str(uuid4()), str(project.id), str(task.id), project.initial_sha, project.initial_sha,
             None, None, 'metric-regression', integration_state, '[]', 0,
             project.created_at.isoformat(), project.updated_at.isoformat()))
    report = ReportService(store, state_root=project_state.owner.state_root).status(project.id)
    metrics = metrics_from_report(report, load_project('expense_cli'), context_compactions=0,
        report_hash='a' * 64, report_path='reports/regression.json')
    assert metrics.integration_failures == expected


def exchange(state, *, turn, finish=FinishReason.STOP, action=None):
    provider = ScriptedInferenceProvider([ScriptedResponse('PRIVATE_MODEL_OUTPUT', finish_reason=finish)])
    request = ModelRequest(call_id=uuid4(), operation_id=uuid4(), session_id=state.control.session_id,
        attempt_id=state.attempt.id, role=ModelRole.WORKER, provider=provider.provider, model=provider.model,
        source_hash='a' * 64, context_hash='b' * 64, prompt_version='test',
        messages=(ModelMessage(role=MessageRole.SYSTEM, content='PRIVATE_SYSTEM_PROMPT'),
                  ModelMessage(role=MessageRole.USER, content='PRIVATE_USER_PROMPT')),
        response_schema={}, estimated_input_tokens=20, max_input_tokens=100, max_output_tokens=20)
    response = asyncio.run(provider.complete(request, cancel=CancellationToken()))
    return ModelExchangeAudit(turn=turn, request=request, request_hash=model_hash(request),
        response=response, response_hash=model_hash(response), action=action,
        outcome=AuditOutcome.REJECTED, error_class='ActionValidationError')


def test_bounded_private_audit_keeps_diagnostics_out_of_events_and_public_report(project_state):
    runtime = _runtime(project_state)
    exchanges = tuple(exchange(project_state, turn=index + 1) for index in range(7))
    exchanges += (exchange(project_state, turn=8, finish=FinishReason.LENGTH),)
    # Valid parsed completion rejected for session semantics is not malformed JSON.
    completion = CompletionAction(action='complete', summary='PRIVATE_COMPLETION', changed_paths=(),
                                  requested_check_ids=(), risks=())
    exchanges += (exchange(project_state, turn=9, action=completion),)
    runtime.record_audits('worker', exchanges, task=project_state.task, attempt=project_state.attempt)
    path = runtime.state_root / 'model-audits' / f'worker-{project_state.attempt.id.hex}.json'
    record = read_record(path, 'local_model_audit', LocalAuditRecord, state_root=runtime.state_root)
    assert record.omitted_exchanges == 5 and [item.turn for item in record.exchanges] == [6, 7, 8, 9]
    row = project_state.store.database.fetch_one("SELECT * FROM events WHERE event_type='model_exchange_summary'")
    assert row['redacted'] == 1 and row['attempt_id'] == str(project_state.attempt.id)
    payload = json.loads(row['payload_json'])
    assert payload == {'role': 'worker', 'responses': 9, 'malformed': 7, 'truncated': 1, 'exchanges': 9}
    assert 'PRIVATE' not in row['payload_json']
    report = ReportService(project_state.store, state_root=project_state.owner.state_root).status(project_state.project.id)
    assert 'PRIVATE' not in report.model_dump_json() and 'model-audits' not in report.model_dump_json()


def test_decoding_queue_measurement_waits_for_real_slot_and_releases_it(project_state, monkeypatch):
    runtime = _runtime(project_state)
    clock = {'ns': 10}
    monkeypatch.setattr(service_module.time, 'perf_counter_ns', lambda: clock['ns'])

    async def scenario():
        entered = asyncio.Event()
        await runtime.conductor._decoding_slot.acquire()

        async def queued():
            async with runtime.conductor._decode(project_state.task, project_state.attempt):
                entered.set()

        waiting = asyncio.create_task(queued())
        await asyncio.sleep(0)
        assert not entered.is_set()
        clock['ns'] += 20_000_000
        runtime.conductor._decoding_slot.release()
        await waiting
        assert entered.is_set() and runtime.conductor._decoding_slot._value == 1

    asyncio.run(scenario())
    row = project_state.store.database.fetch_one("SELECT * FROM events WHERE event_type='runtime_timing'")
    assert json.loads(row['payload_json']) == {'measurement': 'inference_queue_ms', 'duration_ms': 20}


def test_cancelled_queue_wait_does_not_invent_successful_measurement(project_state):
    runtime = _runtime(project_state)

    async def scenario():
        await runtime.conductor._decoding_slot.acquire()

        async def queued():
            async with runtime.conductor._decode(project_state.task, project_state.attempt):
                raise AssertionError('Cancelled task entered the decoding slot')

        waiting = asyncio.create_task(queued())
        await asyncio.sleep(0)
        waiting.cancel()
        await asyncio.gather(waiting, return_exceptions=True)
        runtime.conductor._decoding_slot.release()
        assert runtime.conductor._decoding_slot._value == 1

    asyncio.run(scenario())
    assert project_state.store.database.fetch_one("SELECT COUNT(*) FROM events WHERE event_type='runtime_timing'")[0] == 0
