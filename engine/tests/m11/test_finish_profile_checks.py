"""Profile checks belong before source-bound finish, with repair after failure."""

import asyncio
import hashlib

import pytest

from localforge.errors import ActionValidationError
from localforge.models import CancellationToken, ScriptedResponse
from tests.m5.conftest import worker_fixture
from tests.m5.test_worker import _worker, action_json
from tests.m11.test_worker_finish import check, complete, finish_only

__all__ = ['worker_fixture']


def setup(fixture, monkeypatch, outcomes=()):
    original = fixture['session']
    fixture['session'] = fixture['executor'].open_session(
        operation_id=original.operation_id, session_id=original.session_id,
        attempt_id=original.attempt_id, source_revision=original.source_revision,
        workspace_root=original.workspace_root, baseline_manifest=original.baseline_manifest,
        write_scope=original.write_scope, allowed_check_ids=('pytest', 'compileall', 'ruff'),
        check_manifest=original.check_manifest)
    calls = []

    async def dispatch(request):
        calls.append(request)
        ok = outcomes[len(calls) - 1] if len(calls) <= len(outcomes) else True
        return {'command_id': request.check.command_id,
                'status': 'pass' if ok else 'fail', 'exit_code': 0 if ok else 1}
    monkeypatch.setattr(fixture['dispatcher'], 'dispatch', dispatch)
    return calls


def pending(request):
    branches = request.response_schema['anyOf']
    if len(branches) == 1 and branches[0]['properties'].get('name', {}).get('const') == 'run_check':
        return branches[0]['properties']['arguments']['properties']['command_id'].get('const')


def test_profile_checks_run_before_completion(worker_fixture, monkeypatch):
    calls = setup(worker_fixture, monkeypatch)
    provider, worker = _worker(worker_fixture, [check(), check('compileall'), check('ruff'),
        complete(checks=('compileall', 'pytest', 'ruff'))], required_check_ids=('pytest',),
        finish_check_ids=('compileall', 'ruff'))
    asyncio.run(worker.run(cancel=CancellationToken()))
    assert [pending(r) for r in provider.requests] == [None, 'compileall', 'ruff', None]
    assert finish_only(provider.requests[-1])
    assert [r.check.command_id for r in calls] == ['pytest', 'compileall', 'ruff']


@pytest.mark.parametrize('step', [complete(), check('pytest'), ScriptedResponse(
    action_json('tool', name='git_status', arguments={}))])
def test_pending_check_cannot_be_bypassed(worker_fixture, monkeypatch, step):
    calls = setup(worker_fixture, monkeypatch)
    _, worker = _worker(worker_fixture, [check(), step], required_check_ids=('pytest',),
        finish_check_ids=('ruff',))
    with pytest.raises(ActionValidationError, match='pending finish check'):
        asyncio.run(worker.run(cancel=CancellationToken()))
    assert len(calls) == 1 and worker.audit_records[-1].tool_request is None


def test_failed_lint_allows_repair_and_rechecks_new_source(worker_fixture, monkeypatch):
    calls = setup(worker_fixture, monkeypatch, [True, False])
    session = worker_fixture['session']
    content = (worker_fixture['workspace'] / 'src/app.py').read_bytes()
    patch = ScriptedResponse(action_json('tool', name='apply_patch', arguments={
        'expected_source_hash': session.current_source_hash,
        'edits': [{'operation': 'update', 'path': 'src/app.py',
                   'preimage_sha256': hashlib.sha256(content).hexdigest(),
                   'content': 'def value():\n    return 2\n'}]}))
    provider, worker = _worker(worker_fixture, [check(), check('ruff'), patch, check(),
        check('ruff'), complete(paths=('src/app.py',), checks=('pytest', 'ruff'))],
        required_check_ids=('pytest',), finish_check_ids=('ruff',))
    asyncio.run(worker.run(cancel=CancellationToken()))
    assert pending(provider.requests[1]) == 'ruff'
    assert len(provider.requests[2].response_schema['anyOf']) > 1
    assert pending(provider.requests[4]) == 'ruff'
    assert finish_only(provider.requests[-1])
    assert calls[0].source_hash != calls[-1].source_hash


def test_unapproved_finish_check_is_rejected(worker_fixture):
    with pytest.raises(ValueError, match='not approved'):
        _worker(worker_fixture, [], finish_check_ids=('other.task',))
