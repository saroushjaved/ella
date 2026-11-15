"""Malformed reviewer paths must reject output and settle the attempt."""
import asyncio
import hashlib
from uuid import uuid4

import pytest

from localforge.domain.attempt import AttemptKind, AttemptStatus
from localforge.domain.task import TaskStatus
from localforge.errors import ActionValidationError, PathSecurityError
from localforge.models import CancellationToken, ScriptedInferenceProvider
from localforge.sandbox import SandboxCommandStatus
from localforge.tools.workspace import scan_workspace
from tests.m5.conftest import action_json, worker_fixture
from tests.m10.test_runtime import _runtime
from tests.m11.test_repair_context import action
from tests.m11.test_repair_diagnosis import repair_reviewer

pytest_plugins = ('tests.m10.test_runtime',)
__all__ = ['worker_fixture']


@pytest.mark.parametrize('position', ['before', 'after', 'later_finding', 'scope'])
@pytest.mark.parametrize('invalid_path', ['src/aux.py', 'src/bad?.py', 'src/library.py '])
def test_invalid_diagnostic_path_is_a_review_contract_rejection(worker_fixture, invalid_path, position):
    findings = [dict(severity='high', description='src/app.py: correct the caller.',
                     affected_paths=['src/app.py'])]
    scope = ['src/app.py']
    if position == 'before':
        findings[0]['affected_paths'].insert(0, invalid_path)
    elif position == 'after':
        findings[0]['affected_paths'].append(invalid_path)
    elif position == 'later_finding':
        findings.append(dict(severity='high', description='Dependency evidence.', affected_paths=[invalid_path]))
    else:
        scope.append(invalid_path)
    reviewer, provider = repair_reviewer(worker_fixture, action_json('review', verdict='repair',
        reasoning='Correct the caller.', confidence=1.0, recommended_repair_scope=scope, findings=findings))
    with pytest.raises(ActionValidationError) as caught:
        asyncio.run(reviewer.review(worker_summary='failed', verification=None, cancel=CancellationToken()))
    assert isinstance(caught.value.__cause__, PathSecurityError)
    assert reviewer.audit_record.outcome.value == 'rejected'
    assert reviewer.audit_record.error_class == 'ActionValidationError'
    assert len(provider.requests) == 1


def test_conductor_settles_invalid_diagnostic_path(project_state, fake_guest):
    state = project_state
    task = state.task.model_copy(update={'id': uuid4(), 'status': TaskStatus.PENDING,
        'integrated_sha': None, 'version': 0, 'active_attempt_id': None})
    state.store.create_task(task)
    runtime = _runtime(state)
    workers, reviewers = [], []

    def worker_provider(task, attempt):
        assert attempt.kind is not AttemptKind.REVIEW_REPAIR, 'invalid review must not reach a worker'
        fake_guest.status = SandboxCommandStatus.FAIL
        root = runtime.state_root / 'worker-inputs' / attempt.id.hex
        current = root / 'src/cli.py'
        edit = dict(operation='update' if current.exists() else 'create', path='src/cli.py',
                    content=f'def main():\n    return {attempt.ordinal}\n')
        steps = []
        if current.exists():
            edit['preimage_sha256'] = hashlib.sha256(current.read_bytes()).hexdigest()
            steps.append(action('tool', name='read_file', arguments={'path':'src/cli.py', 'max_bytes':1024}))
        steps += [action('tool', name='apply_patch', arguments={
            'expected_source_hash':scan_workspace(root).source_hash, 'edits':[edit]}),
            action('tool', name='run_check', arguments={'command_id':'pytest'}),
            action('complete', summary='attempted correction', changed_paths=['src/cli.py'],
                   requested_check_ids=['pytest'], risks=[])]
        provider = ScriptedInferenceProvider(steps)
        workers.append(provider)
        return provider

    runtime.conductor.provider_factory = worker_provider
    def reviewer_provider(task, attempt):
        provider = ScriptedInferenceProvider([
        action('review', verdict='repair', confidence=1.0, reasoning='Correct the caller.',
            recommended_repair_scope=['src/cli.py'], findings=[dict(severity='high',
            description='src/cli.py: correct the caller.', affected_paths=['src/aux.py','src/cli.py'])])])
        reviewers.append(provider)
        return provider
    runtime.conductor.reviewer_factory = reviewer_provider
    observed = {}

    async def scenario():
        for _ in range(3):
            prepared = runtime.conductor.prepare(state.store.get_task(task.id))
            observed['attempt_id'] = prepared.ticket.attempt_id
            try:
                await runtime.conductor.run_one(state.project.id, prepared)
            except PathSecurityError as exc:
                observed['escaped_exception'] = type(exc).__name__
                break

    asyncio.run(scenario())
    attempt = state.store.get_attempt(observed['attempt_id'])
    current_task = state.store.get_task(task.id)
    print({'escaped_exception':observed.get('escaped_exception'), 'attempt_status':attempt.status.value,
           'task_status':current_task.status.value, 'worker_count':len(workers)})
    assert attempt.status is AttemptStatus.FAILED
    assert 'escaped_exception' not in observed

    from localforge.domain.attempt import FailureClass
    assert attempt.failure_class is FailureClass.UNKNOWN
    assert current_task.status is not TaskStatus.ACTIVE
    assert len(workers) == 2 and len(reviewers) == 1
    assert len(reviewers[0].requests) == 1
