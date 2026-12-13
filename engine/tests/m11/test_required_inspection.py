"""Approved check inputs are inspected before any worker mutation or check."""

from __future__ import annotations

import asyncio
import hashlib
from types import SimpleNamespace
from uuid import uuid4

import pytest

from localforge.conductor.service import Conductor
from localforge.domain.task import TaskStatus, ValidationPolicy
from localforge.errors import ActionValidationError, WorkerLimitError
from localforge.models import (
    AuditOutcome,
    CancellationToken,
    ScriptedInferenceProvider,
    ScriptedResponse,
)
from localforge.profiles import PythonProfileConfig, TrustedCheck, build_python_profile
from tests.m5.conftest import worker_fixture
from tests.m5.test_worker import _worker, action_json
from tests.m10.test_runtime import _runtime

__all__ = ['worker_fixture']
pytest_plugins = ('tests.m10.test_runtime',)


def read(path='tests/test_app.py', **arguments):
    return ScriptedResponse(action_json('tool', name='read_file',
        arguments={'path': path, 'max_bytes': 1024, **arguments}))


def done():
    return ScriptedResponse(action_json('complete', summary='Inspected', changed_paths=[],
        requested_check_ids=[], risks=[]))


def test_inspection_schema_then_normal_tools_and_verified_patch(worker_fixture):
    initial = worker_fixture['session'].current_source_hash
    workspace = worker_fixture['workspace']
    original = (workspace / 'src/app.py').read_bytes()
    provider, worker = _worker(worker_fixture, [read(),
        ScriptedResponse(action_json('tool', name='apply_patch', arguments={
            'expected_source_hash': initial, 'edits': [{'operation': 'update', 'path': 'src/app.py',
                'preimage_sha256': hashlib.sha256(original).hexdigest(), 'content': 'VALUE = 2\n'}]})),
        ScriptedResponse(action_json('tool', name='run_check', arguments={'command_id': 'pytest'})),
        ScriptedResponse(action_json('complete', summary='Updated', changed_paths=['src/app.py'],
            requested_check_ids=['pytest'], risks=[]))], required_read_paths=('tests/test_app.py',),
        required_tool_names=('apply_patch', 'run_check'))
    result = asyncio.run(worker.run(cancel=CancellationToken()))
    branch, = provider.requests[0].response_schema['anyOf']
    assert branch['properties']['name']['const'] == 'read_file'
    arguments = branch['properties']['arguments']
    assert arguments['properties']['path']['enum'] == ['tests/test_app.py']
    assert arguments['properties']['max_bytes']['const'] == 1024
    assert 'max_bytes' in arguments['required']
    assert len(provider.requests[1].response_schema['anyOf']) == 7
    assert result.turns[0].tool_result.value['content'].startswith('from src.app')
    assert (workspace / 'src/app.py').read_text() == 'VALUE = 2\n'
    assert len(worker_fixture['dispatcher'].requests) == 1
    assert worker_fixture['executor'].registry.schema_bytes()


@pytest.mark.parametrize('step', [
    ScriptedResponse(action_json('tool', name='apply_patch', arguments={})),
    ScriptedResponse(action_json('tool', name='run_check', arguments={'command_id': 'pytest'})),
    done(), read('src/app.py'), read(max_bytes=2048), read(start_line=2), read(end_line=1),
], ids=['patch', 'check', 'complete', 'wrong-path', 'oversized', 'skipped-prefix', 'shortened-read'])
def test_provider_cannot_bypass_inspection_gate(worker_fixture, step):
    before = (worker_fixture['workspace'] / 'src/app.py').read_bytes()
    _, worker = _worker(worker_fixture, [step], required_read_paths=('tests/test_app.py',))
    with pytest.raises(ActionValidationError, match='inspect required'):
        asyncio.run(worker.run(cancel=CancellationToken()))
    assert worker.audit_records[0].outcome is AuditOutcome.REJECTED
    assert worker.audit_records[0].tool_request is None
    assert (worker_fixture['workspace'] / 'src/app.py').read_bytes() == before
    assert worker_fixture['dispatcher'].requests == []


def test_failed_read_does_not_unlock_other_tools(worker_fixture):
    _, worker = _worker(worker_fixture, [read(expected_sha256='f' * 64), done()],
        required_read_paths=('tests/test_app.py',))
    with pytest.raises(ActionValidationError, match='inspect required'):
        asyncio.run(worker.run(cancel=CancellationToken()))
    assert not worker.audit_records[0].tool_result.ok
    assert worker.audit_records[1].tool_request is None


def test_all_required_inputs_must_be_read(worker_fixture):
    provider, worker = _worker(worker_fixture, [read(), read('src/app.py'), done()],
        required_read_paths=('tests/test_app.py', 'src/app.py'))
    asyncio.run(worker.run(cancel=CancellationToken()))
    branch, = provider.requests[1].response_schema['anyOf']
    assert branch['properties']['arguments']['properties']['path']['enum'] == ['src/app.py']
    assert len(provider.requests[2].response_schema['anyOf']) == 8


def test_repeated_failed_inspection_is_bounded(worker_fixture):
    _, worker = _worker(worker_fixture, [read(expected_sha256='f' * 64)] * 16,
        required_read_paths=('tests/test_app.py',))
    with pytest.raises(WorkerLimitError, match='identical failed tool'):
        asyncio.run(worker.run(cancel=CancellationToken()))
    assert len(worker.audit_records) == 3


def test_missing_required_source_fails_before_inference(worker_fixture):
    with pytest.raises(ValueError, match='absent from the source manifest'):
        _worker(worker_fixture, [done()], required_read_paths=('missing.py',))


def test_bounded_read_verifies_full_source_but_returns_only_excerpt(worker_fixture):
    # Even tiny response budgets must verify the whole file's preimage hash.
    provider, worker = _worker(worker_fixture, [read(max_bytes=8), done()])
    result = asyncio.run(worker.run(cancel=CancellationToken()))
    tool = result.turns[0].tool_result
    content = (worker_fixture['source'] / 'tests/test_app.py').read_bytes()
    assert tool.ok and tool.truncated
    assert len(tool.value['content'].encode()) <= 8
    assert tool.value['sha256'] == hashlib.sha256(content).hexdigest()
    assert len(provider.requests) == 2


def test_conductor_selects_only_existing_explicit_approved_pytest_inputs(worker_fixture):
    profile = build_python_profile(PythonProfileConfig(task_checks=(TrustedCheck(
        command_id='task.fixture', category='task', executable='python', working_directory='tests',
        argv=('-m', 'pytest', '-q', 'test_app.py::test_value', '../src/app.py', 'missing.py', '--config=x.py')),)))
    conductor = SimpleNamespace(profile=profile)
    task = SimpleNamespace(validation_policy=SimpleNamespace(required_command_ids=('task.fixture', 'pytest')))
    selected = Conductor._required_read_paths(conductor, task, worker_fixture['session'].baseline_manifest)
    assert selected == ('tests/test_app.py',)
    provider, worker = _worker(worker_fixture, [read(), done()], required_read_paths=selected)
    asyncio.run(worker.run(cancel=CancellationToken()))
    assert provider.requests[0].response_schema['anyOf'][0]['properties']['name']['const'] == 'read_file'


def test_inherited_inspection_does_not_expand_scope_or_include_absent_files(worker_fixture):
    conductor = SimpleNamespace(profile=build_python_profile())
    task = SimpleNamespace(validation_policy=SimpleNamespace(required_command_ids=('pytest',)),
                           write_scope=('src',))
    source = worker_fixture['session'].baseline_manifest
    assert Conductor._required_read_paths(conductor, task, source) == ()
    selected = Conductor._required_read_paths(conductor, task, source,
        inherited_paths=('src/app.py', 'tests/test_app.py', 'src/missing.py', 'README.md'))
    assert selected == ('src/app.py',)


@pytest.mark.parametrize('worker_check', ['task.fixture', 'compileall', 'ruff'])
def test_real_conductor_enforces_inspection_then_verifies_and_integrates(project_state, fake_guest, worker_check):
    state = project_state
    task = state.task.model_copy(update={'id': uuid4(), 'status': TaskStatus.PENDING,
        'integrated_sha': None, 'version': 0, 'active_attempt_id': None,
        'validation_policy': ValidationPolicy(required_command_ids=('task.fixture',))})
    state.store.create_task(task)
    runtime = _runtime(state)
    profile = build_python_profile(PythonProfileConfig(task_checks=(TrustedCheck(
        command_id='task.fixture', category='task', executable='python',
        argv=('-m', 'pytest', '-q', 'tracked.py')),)))
    runtime.profile = runtime.conductor.profile = profile
    providers = []

    def provider_factory(task, attempt):
        from localforge.tools.workspace import scan_workspace
        root = runtime.state_root / 'worker-inputs' / attempt.id.hex
        checks = ([worker_check, 'compileall', 'ruff'] if worker_check == 'task.fixture'
                  else [worker_check])
        provider = ScriptedInferenceProvider([read('tracked.py'),
            ScriptedResponse(action_json('tool', name='apply_patch', arguments={
                'expected_source_hash': scan_workspace(root).source_hash,
                'edits': [{'operation': 'create', 'path': 'src/cli.py', 'content': 'VALUE = 42\n'}]})),
            *(ScriptedResponse(action_json('tool', name='run_check', arguments={'command_id': command_id}))
              for command_id in checks),
            ScriptedResponse(action_json('complete', summary='Created', changed_paths=['src/cli.py'],
                requested_check_ids=sorted(checks), risks=[]))])
        providers.append(provider)
        return provider

    runtime.conductor.provider_factory = provider_factory
    prepared = runtime.conductor.prepare(task)
    report = asyncio.run(runtime.conductor.run_one(state.project.id, prepared))
    assert report is not None
    assert report.command_ids == ('task.fixture',)
    assert tuple(command.command_id for command in fake_guest.requests[0].checks) == (worker_check,)
    assert state.store.get_task(task.id).status is TaskStatus.INTEGRATED
    assert len(fake_guest.requests) >= 2
    first, = providers[0].requests[0].response_schema['anyOf']
    assert first['properties']['arguments']['properties']['path']['enum'] == ['tracked.py']
    assert state.store.database.fetch_one('SELECT count(*) FROM model_calls')[0] == 0


def test_worker_optional_checks_do_not_expose_other_task_or_global_test_commands():
    profile = build_python_profile(PythonProfileConfig(include_typecheck=True,
        include_integration=True, task_checks=tuple(TrustedCheck(command_id=name,
            category='task', executable='python', argv=('-m', 'pytest', '-q'))
            for name in ('task.current', 'task.future'))))
    task = SimpleNamespace(validation_policy=ValidationPolicy(required_command_ids=('task.current',)))
    assert Conductor._worker_check_ids(SimpleNamespace(profile=profile), task) == (
        'compileall', 'ruff', 'task.current')
