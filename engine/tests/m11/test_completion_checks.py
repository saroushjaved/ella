"""Completion declares unique checks actually requested through the broker."""

from __future__ import annotations

import asyncio

import pytest

from localforge.errors import ActionValidationError
from localforge.models import CancellationToken, ScriptedResponse
from localforge.tools import ToolResult
from tests.m5.conftest import worker_fixture
from tests.m5.test_worker import _worker, action_json

__all__ = ['worker_fixture']


def check(command_id='pytest'):
    return ScriptedResponse(action_json('tool', name='run_check', arguments={'command_id': command_id}))


def complete(checks):
    return ScriptedResponse(action_json('complete', summary='Observed checks',
        changed_paths=[], requested_check_ids=checks, risks=[]))


def declared_checks(request):
    branch = next(item for item in request.response_schema['anyOf']
        if item['properties'].get('action', {}).get('const') == 'complete')
    return branch['properties']['requested_check_ids']['const']


def test_completion_generation_binds_only_dispatched_checks(worker_fixture):
    provider, worker = _worker(worker_fixture, [check(), complete(['pytest'])])
    result = asyncio.run(worker.run(cancel=CancellationToken()))
    assert declared_checks(provider.requests[0]) == []
    assert declared_checks(provider.requests[1]) == ['pytest']
    assert result.completion.requested_check_ids == ('pytest',)
    assert len(worker_fixture['dispatcher'].requests) == 1


@pytest.mark.parametrize('steps', [[complete(['pytest'])], [check(), complete([])]],
    ids=['claims-undispatched', 'omits-dispatched'])
def test_provider_cannot_bypass_actual_requested_check_binding(worker_fixture, steps):
    provider, worker = _worker(worker_fixture, steps)
    with pytest.raises(ActionValidationError, match='check declaration'):
        asyncio.run(worker.run(cancel=CancellationToken()))
    assert worker.audit_records[-1].outcome.value == 'rejected'
    assert worker.audit_records[-1].tool_request is None
    assert len(provider.requests) == len(steps)


@pytest.mark.parametrize('status', ['pass', 'fail', 'timeout', 'environment_error'])
def test_requested_check_is_declared_regardless_of_check_outcome(worker_fixture, monkeypatch, status):
    async def dispatch(request):
        return {'command_id': request.check.command_id, 'status': status}

    monkeypatch.setattr(worker_fixture['dispatcher'], 'dispatch', dispatch)
    provider, worker = _worker(worker_fixture, [check(), complete(['pytest'])])
    asyncio.run(worker.run(cancel=CancellationToken()))
    assert declared_checks(provider.requests[-1]) == ['pytest']


def test_rejected_broker_request_does_not_become_a_dispatched_check(worker_fixture, monkeypatch):
    async def reject(request, session):
        return ToolResult(call_id=request.call_id, ok=False, error_class='policy_rejected',
            stderr='Check not dispatched.', duration_ms=0)

    monkeypatch.setattr(worker_fixture['executor'], 'execute', reject)
    provider, worker = _worker(worker_fixture, [check(), complete([])])
    asyncio.run(worker.run(cancel=CancellationToken()))
    assert declared_checks(provider.requests[-1]) == []
    assert worker_fixture['dispatcher'].requests == []


def test_repeated_optional_checks_have_one_canonical_entry(worker_fixture):
    fixture = dict(worker_fixture)
    original = fixture['session']
    fixture['session'] = fixture['executor'].open_session(
        operation_id=original.operation_id, session_id=original.session_id,
        attempt_id=original.attempt_id, source_revision=original.source_revision,
        workspace_root=original.workspace_root, baseline_manifest=original.baseline_manifest,
        write_scope=original.write_scope, allowed_check_ids=('ruff', 'pytest'),
        check_manifest=original.check_manifest,
    )
    provider, worker = _worker(fixture, [check('ruff'), check(), check('ruff'),
        complete(['pytest', 'ruff'])])
    result = asyncio.run(worker.run(cancel=CancellationToken()))
    assert [declared_checks(request) for request in provider.requests] == [
        [], ['ruff'], ['pytest', 'ruff'], ['pytest', 'ruff']]
    assert result.completion.requested_check_ids == ('pytest', 'ruff')
    assert len(fixture['dispatcher'].requests) == 3


def test_duplicate_completion_ids_still_fail_strict_action_validation(worker_fixture):
    provider, worker = _worker(worker_fixture, [check(), complete(['pytest', 'pytest'])])
    with pytest.raises(ActionValidationError, match='required action schema'):
        asyncio.run(worker.run(cancel=CancellationToken()))
    assert declared_checks(provider.requests[-1]) == ['pytest']
    assert len(worker_fixture['dispatcher'].requests) == 1
