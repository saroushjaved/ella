"""Source-bound finish admission prevents successful checks turning into tool loops."""

from __future__ import annotations

import asyncio
import hashlib

import pytest

from localforge.errors import ActionValidationError, WorkerLimitError
from localforge.models import CancellationToken, ScriptedResponse
from localforge.tools import ToolResult
from tests.m5.conftest import worker_fixture
from tests.m5.test_worker import _worker, action_json

__all__ = ['worker_fixture']


def check(command_id='pytest'):
    return ScriptedResponse(action_json('tool', name='run_check', arguments={'command_id': command_id}))


def complete(paths=(), checks=('pytest',)):
    return ScriptedResponse(action_json('complete', summary='Checks observed', changed_paths=list(paths),
        requested_check_ids=list(checks), risks=[]))


def finish_only(request):
    return [branch['properties']['action']['const'] for branch in request.response_schema['anyOf']] == ['complete']


def passing_dispatch(monkeypatch, fixture):
    async def dispatch(request):
        fixture['dispatcher'].requests.append(request)
        return {'command_id': request.check.command_id, 'status': 'pass', 'exit_code': 0}
    monkeypatch.setattr(fixture['dispatcher'], 'dispatch', dispatch)


def test_current_source_checks_offer_only_validated_finish(worker_fixture, monkeypatch):
    passing_dispatch(monkeypatch, worker_fixture)
    provider, worker = _worker(worker_fixture, [check(), complete()], required_check_ids=('pytest',))
    result = asyncio.run(worker.run(cancel=CancellationToken()))
    assert not finish_only(provider.requests[0]) and finish_only(provider.requests[1])
    assert result.completion.requested_check_ids == ('pytest',)
    assert len(worker_fixture['dispatcher'].requests) == 1


@pytest.mark.parametrize('step', [check(), ScriptedResponse(action_json('tool', name='git_status', arguments={}))])
def test_provider_cannot_bypass_source_bound_finish(worker_fixture, monkeypatch, step):
    passing_dispatch(monkeypatch, worker_fixture)
    provider, worker = _worker(worker_fixture, [check(), step], required_check_ids=('pytest',))
    with pytest.raises(ActionValidationError, match='must declare completion'):
        asyncio.run(worker.run(cancel=CancellationToken()))
    assert finish_only(provider.requests[-1])
    assert worker.audit_records[-1].tool_request is None
    assert len(worker_fixture['dispatcher'].requests) == 1


@pytest.mark.parametrize('value,truncated,ok', [
    ({'command_id': 'pytest', 'status': 'fail', 'exit_code': 1}, False, True),
    ({'command_id': 'pytest', 'status': 'timeout', 'exit_code': 0}, False, True),
    ({'command_id': 'pytest', 'status': 'pass', 'exit_code': False}, False, True),
    ({'command_id': 'other', 'status': 'pass', 'exit_code': 0}, False, True),
    ({'command_id': 'pytest', 'status': 'pass'}, False, True),
    ({'command_id': 'pytest', 'status': 'pass', 'exit_code': 0}, True, True),
    ({'command_id': 'pytest', 'status': 'pass', 'exit_code': 0}, False, False),
])
def test_incomplete_or_failed_receipt_cannot_force_finish(worker_fixture, monkeypatch, value, truncated, ok):
    async def execute(request, session):
        return ToolResult(call_id=request.call_id, ok=ok, value=value, truncated=truncated,
            error_class=None if ok else 'policy_rejected', duration_ms=0)
    monkeypatch.setattr(worker_fixture['executor'], 'execute', execute)
    provider, worker = _worker(worker_fixture, [check(), complete(checks=('pytest',) if ok else ())],
        required_check_ids=('pytest',))
    asyncio.run(worker.run(cancel=CancellationToken()))
    assert not finish_only(provider.requests[-1])


def test_source_change_invalidates_prior_passing_finish_checks(worker_fixture, monkeypatch):
    fixture = dict(worker_fixture)
    original = fixture['session']
    fixture['session'] = fixture['executor'].open_session(
        operation_id=original.operation_id, session_id=original.session_id,
        attempt_id=original.attempt_id, source_revision=original.source_revision,
        workspace_root=original.workspace_root, baseline_manifest=original.baseline_manifest,
        write_scope=original.write_scope, allowed_check_ids=('pytest', 'ruff'),
        check_manifest=original.check_manifest)
    passing_dispatch(monkeypatch, fixture)
    path = fixture['workspace'] / 'src/app.py'
    patch = ScriptedResponse(action_json('tool', name='apply_patch', arguments={
        'expected_source_hash': fixture['session'].current_source_hash,
        'edits': [{'operation': 'update', 'path': 'src/app.py',
                   'preimage_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                   'content': 'def value():\n    return 2\n'}]}))
    provider, worker = _worker(fixture, [check(), patch, check('ruff'), check(),
        complete(paths=('src/app.py',), checks=('pytest', 'ruff'))], required_check_ids=('pytest', 'ruff'))
    asyncio.run(worker.run(cancel=CancellationToken()))
    assert [finish_only(request) for request in provider.requests] == [False, False, False, False, True]
    assert fixture['dispatcher'].requests[0].source_hash != fixture['dispatcher'].requests[-1].source_hash


def test_failed_optional_check_prevents_forced_finish(worker_fixture, monkeypatch):
    fixture = dict(worker_fixture)
    original = fixture['session']
    fixture['session'] = fixture['executor'].open_session(
        operation_id=original.operation_id, session_id=original.session_id,
        attempt_id=original.attempt_id, source_revision=original.source_revision,
        workspace_root=original.workspace_root, baseline_manifest=original.baseline_manifest,
        write_scope=original.write_scope, allowed_check_ids=('pytest', 'ruff'),
        check_manifest=original.check_manifest)
    calls = []

    async def dispatch(request):
        calls.append(request)
        failed = len(calls) == 1
        return {'command_id': request.check.command_id, 'status': 'fail' if failed else 'pass',
                'exit_code': 1 if failed else 0}

    monkeypatch.setattr(fixture['dispatcher'], 'dispatch', dispatch)
    provider, worker = _worker(fixture, [check('ruff'), check(), check('ruff'),
        complete(checks=('pytest', 'ruff'))], required_check_ids=('pytest',))
    asyncio.run(worker.run(cancel=CancellationToken()))
    assert [finish_only(request) for request in provider.requests] == [False, False, False, True]


@pytest.mark.parametrize('paths,checks', [(('wrong.py',), ('pytest',)), ((), ())])
def test_finish_still_validates_completion_declarations(worker_fixture, monkeypatch, paths, checks):
    passing_dispatch(monkeypatch, worker_fixture)
    _, worker = _worker(worker_fixture, [check(), complete(paths=paths, checks=checks)],
        required_check_ids=('pytest',))
    with pytest.raises(ActionValidationError, match='declaration'):
        asyncio.run(worker.run(cancel=CancellationToken()))


def test_finish_cannot_skip_required_mutation(worker_fixture, monkeypatch):
    passing_dispatch(monkeypatch, worker_fixture)
    provider, worker = _worker(worker_fixture, [check(), check(), check()],
        required_check_ids=('pytest',), required_tool_names=('apply_patch', 'run_check'))
    with pytest.raises(WorkerLimitError, match='identical observation'):
        asyncio.run(worker.run(cancel=CancellationToken()))
    assert not any(finish_only(request) for request in provider.requests)


def test_required_finish_checks_must_be_approved(worker_fixture):
    with pytest.raises(ValueError, match='not approved'):
        _worker(worker_fixture, [], required_check_ids=('unapproved',))
