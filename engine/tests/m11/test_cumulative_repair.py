"""Repairs retain verified work without trusting mutable worker leftovers."""

from __future__ import annotations

import asyncio
import hashlib
from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from localforge.conductor.feedback import IntegrationCheckFailed
from localforge.conductor.recovery import RecoveryService
from localforge.conductor.recovery_records import read_record, record_path
from localforge.domain.attempt import AttemptKind, AttemptStatus, FailureClass
from localforge.domain.task import TaskStatus
from localforge.errors import LocalForgeError
from localforge.models import ScriptedInferenceProvider
from localforge.repository.exchange import CandidateCommit
from localforge.sandbox import SandboxCommandStatus
from localforge.scheduler import Scheduler
from localforge.tools.workspace import scan_workspace
from tests.m10.test_runtime import _runtime
from tests.m11.test_repair_context import action

pytest_plugins = ('tests.m10.test_runtime',)


@pytest.fixture
def rejected_candidate(project_state, fake_guest, request):
    state = project_state
    task = state.task.model_copy(update={'id': uuid4(), 'status': TaskStatus.PENDING,
        'integrated_sha': None, 'version': 0, 'active_attempt_id': None})
    state.store.create_task(task)
    runtime = _runtime(state)
    conductor = runtime.conductor
    original_verifier = conductor.trial_verifier
    failure = getattr(request, 'param', 'integration')
    fake_guest.status = SandboxCommandStatus.FAIL if failure == 'verification' else SandboxCommandStatus.PASS

    def reject(trial):
        original_verifier(trial)
        raise IntegrationCheckFailed(None)

    conductor.trial_verifier = reject

    def provider(_task, attempt):
        root = runtime.state_root / 'worker-inputs' / attempt.id.hex
        responses = [
            action('tool', name='apply_patch', arguments={
                'expected_source_hash': scan_workspace(root).source_hash,
                'edits': [{'operation': 'create', 'path': 'src/cli.py', 'content': 'VALUE = 41\n'},
                          {'operation': 'create', 'path': 'src/keep.py', 'content': 'PRESERVED = True\n'}]}),
            action('tool', name='run_check', arguments={'command_id': 'pytest'}),
            *(action('tool', name='run_check', arguments={'command_id': command})
              for command in ('compileall', 'ruff') if fake_guest.status is SandboxCommandStatus.PASS),
            action('complete', summary='Created modules', changed_paths=['src/cli.py', 'src/keep.py'],
                   requested_check_ids=(['compileall', 'pytest', 'ruff']
                       if fake_guest.status is SandboxCommandStatus.PASS else ['pytest']), risks=[]),
        ]
        return ScriptedInferenceProvider(responses[:-1] if failure == 'worker-abort' else responses)

    conductor.provider_factory = provider
    prepared = conductor.prepare(task)
    assert asyncio.run(conductor.run_one(state.project.id, prepared)) is None
    settled = state.store.get_attempt(prepared.ticket.attempt_id)
    assert settled.failure_class.value == {'integration': 'integration',
        'verification': 'verification', 'worker-abort': 'implementation'}[failure]
    assert state.store.get_task(task.id).status is TaskStatus.PENDING
    conductor.trial_verifier = original_verifier
    fake_guest.status = SandboxCommandStatus.PASS
    yield state, runtime, task, prepared, settled


@pytest.mark.parametrize('advance_tip,rejected_candidate', [(False, 'integration'),
    (True, 'integration'), (False, 'verification'), (False, 'worker-abort')], indirect=['rejected_candidate'])
def test_integration_repair_preserves_work_and_original_parent(rejected_candidate, advance_tip):
    state, runtime, task, first, previous = rejected_candidate
    conductor = runtime.conductor
    if advance_tip:
        manager = conductor.manager
        repository = manager.require_admitted()
        tree = manager.plumbing(repository, ['rev-parse', f'{previous.base_sha}^{{tree}}']).stdout.decode().strip()
        tip = manager.plumbing(repository, ['commit-tree', tree, '-p', previous.base_sha],
            input_bytes=b'Independent integration\n',
            environment=manager.identity_environment_at(datetime.now(UTC))).stdout.decode().strip()
        project = state.store.get_project(task.project_id)
        manager.update_ref(project.integration_ref, tip, project.integration_tip, message='test independent integration')
        state.store.save_project(project.model_copy(update={'integration_tip': tip,
            'version': project.version + 1}), expected_version=project.version)
    # Mutable worker leftovers are never a repair source.
    (first.worker_root / 'src/keep.py').write_text('TAMPERED = True\n')
    prepared = conductor.prepare(state.store.get_task(task.id))
    assert (prepared.worker_root / 'src/keep.py').read_text() == 'PRESERVED = True\n'
    assert (prepared.worker_root / 'src/cli.py').read_text() == 'VALUE = 41\n'

    def repair(_task, attempt):
        assert attempt.kind is AttemptKind.LOCAL_REPAIR
        assert attempt.previous_attempt_id == previous.id
        return ScriptedInferenceProvider([
            action('tool', name='read_file', arguments={'path': 'src/cli.py', 'max_bytes': 1024}),
            action('tool', name='read_file', arguments={'path': 'src/keep.py', 'max_bytes': 1024}),
            action('tool', name='apply_patch', arguments={
                'expected_source_hash': scan_workspace(prepared.worker_root).source_hash,
                'edits': [{'operation': 'update', 'path': 'src/cli.py',
                           'preimage_sha256': hashlib.sha256(b'VALUE = 41\n').hexdigest(),
                           'content': 'VALUE = 42\n'}]}),
            action('tool', name='run_check', arguments={'command_id': 'pytest'}),
            action('tool', name='run_check', arguments={'command_id': 'compileall'}),
            action('tool', name='run_check', arguments={'command_id': 'ruff'}),
            action('complete', summary='Repaired one module', changed_paths=['src/cli.py'],
                   requested_check_ids=['compileall', 'pytest', 'ruff'], risks=[]),
        ])

    conductor.provider_factory = repair
    report = asyncio.run(conductor.run_one(state.project.id, prepared))
    assert report is not None
    manager = conductor.manager
    repository = manager.require_admitted()
    parents = manager.plumbing(repository, ['rev-list', '--parents', '-n', '1', report.candidate_sha]).stdout.decode().split()
    assert parents == [report.candidate_sha, previous.base_sha]
    assert manager.plumbing(repository, ['show', f'{report.integrated_sha}:src/keep.py']).stdout == b'PRESERVED = True\n'
    assert manager.plumbing(repository, ['show', f'{report.integrated_sha}:src/cli.py']).stdout == b'VALUE = 42\n'
    # The normal restart validator accepts the seeded source and candidate.
    recovery = RecoveryService(store=state.store, manager=manager, state_root=runtime.state_root,
                               session_id=uuid4(), owner=state.owner)
    candidate = read_record(record_path(runtime.state_root, 'candidate', report.attempt_id),
                            'candidate', CandidateCommit, state_root=runtime.state_root)
    recovery._validate_candidate_artifacts(candidate)
    record_path(runtime.state_root, 'repair_input', report.attempt_id).unlink()
    with pytest.raises(LocalForgeError, match='missing its repair lineage'):
        recovery._validate_candidate_artifacts(candidate)
    assert state.store.database.fetch_one('SELECT count(*) FROM model_calls')[0] == 0
    if advance_tip:
        assert report.integrated_sha != report.candidate_sha


@pytest.mark.parametrize('mutation', ['frozen-bytes', 'candidate-ref', 'scope'])
def test_repair_rejects_corrupt_or_out_of_scope_seed(rejected_candidate, mutation):
    state, runtime, task, prepared, previous = rejected_candidate
    conductor = runtime.conductor
    if mutation == 'frozen-bytes':
        (runtime.state_root / 'exchanges' / previous.id.hex / 'src/keep.py').write_text('TAMPERED = True\n')
    elif mutation == 'candidate-ref':
        conductor.manager.update_ref(previous.candidate_ref, previous.base_sha,
                                     state.store.get_task(task.id).candidate_sha or conductor.manager.read_ref(previous.candidate_ref),
                                     message='test corrupt candidate ref')
    else:
        current = state.store.get_task(task.id)
        state.store.save_task(current.model_copy(update={'write_scope': ('src/cli.py',),
            'version': current.version + 1}), state.store.get_task_dependencies(task.id),
            expected_version=current.version)
    with pytest.raises((LocalForgeError, ValueError)):
        conductor.prepare(state.store.get_task(task.id))
    assert state.store.database.fetch_one('SELECT count(*) FROM attempts WHERE task_id=?', (str(task.id),))[0] == 1
    assert conductor.manager.read_ref(state.project.integration_ref) == previous.base_sha


@pytest.mark.parametrize('mutation', ['task-version', 'previous-version', 'integration-tip'])
def test_prepared_repair_claim_is_fenced(rejected_candidate, mutation):
    state, runtime, task, first, previous = rejected_candidate
    prepared = runtime.conductor.prepare(state.store.get_task(task.id))
    if mutation == 'task-version':
        current = state.store.get_task(task.id)
        state.store.save_task(current.model_copy(update={'version': current.version + 1}),
                              state.store.get_task_dependencies(task.id),
                              expected_version=current.version)
    elif mutation == 'previous-version':
        state.store.save_attempt(previous.model_copy(update={'version': previous.version + 1}),
            expected_version=previous.version, expected_session_id=previous.session_id)
    else:
        ticket = replace(prepared.ticket, expected_integration_tip='f' * 40)
        prepared = replace(prepared, ticket=ticket)
    scheduler = Scheduler(state.store, session_id=runtime.conductor.session_id,
                          claim_inputs={task.id: prepared.ticket}, logical_workers=1)
    assert scheduler.claim_ready(state.project.id, 1) == ()
    assert state.store.get_task(task.id).status is TaskStatus.PENDING


@pytest.mark.parametrize('interrupted', [False, True])
def test_failure_before_editing_preserves_the_prior_immutable_input(rejected_candidate, interrupted):
    state, runtime, task, first, previous = rejected_candidate
    conductor = runtime.conductor
    prepared = conductor.prepare(state.store.get_task(task.id))
    scheduler = Scheduler(state.store, session_id=conductor.session_id,
                          claim_inputs={task.id: prepared.ticket}, logical_workers=1)
    attempt = scheduler.claim_ready(task.project_id, 1)[0]
    conductor.coordinator.advance(attempt.id, AttemptStatus.RUNNING)
    if interrupted:
        conductor.coordinator.stop(attempt.id, cancelled=False)
    else:
        conductor.coordinator.advance(attempt.id, AttemptStatus.VERIFYING)
        conductor._fail(attempt, state.store.get_task(task.id), FailureClass.IMPLEMENTATION,
                        'context could not be assembled before editing')
    assert not record_path(runtime.state_root, 'frozen', attempt.id).exists()
    retry = conductor.prepare(state.store.get_task(task.id))
    assert (retry.worker_root / 'src/keep.py').read_text() == 'PRESERVED = True\n'
    assert (retry.worker_root / 'src/cli.py').read_text() == 'VALUE = 41\n'
    next_attempt = Scheduler(state.store, session_id=conductor.session_id,
        claim_inputs={task.id: retry.ticket}, logical_workers=1).claim_ready(task.project_id, 1)[0]
    recovery = RecoveryService(store=state.store, manager=conductor.manager,
        state_root=runtime.state_root, session_id=uuid4(), owner=state.owner)
    assert recovery._source(task.project_id, next_attempt) == retry.source


def test_repair_cannot_skip_inherited_source_inspection(rejected_candidate):
    state, runtime, task, first, previous = rejected_candidate
    conductor = runtime.conductor
    provider = ScriptedInferenceProvider([action('tool', name='git_diff', arguments={})])
    conductor.provider_factory = lambda task, attempt: provider
    prepared = conductor.prepare(state.store.get_task(task.id))
    assert asyncio.run(conductor.run_one(task.project_id, prepared)) is None
    settled = state.store.get_attempt(prepared.ticket.attempt_id)
    assert settled.failure_class is FailureClass.PROTOCOL
    branch, = provider.requests[0].response_schema['anyOf']
    assert branch['properties']['name']['const'] == 'read_file'
    assert branch['properties']['arguments']['properties']['path']['enum'] == ['src/cli.py', 'src/keep.py']
    assert (prepared.worker_root / 'src/keep.py').read_text() == 'PRESERVED = True\n'
