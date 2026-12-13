from __future__ import annotations

import asyncio
import hashlib
import json
import re
from uuid import uuid4

import pytest

from localforge.errors import ActionValidationError, WorkerLimitError
from localforge.models import CancellationToken, ScriptedResponse
from localforge.tools import ToolRegistry, ToolRequest
from tests.m5.conftest import worker_fixture
from tests.m5.test_worker import _worker, action_json

__all__ = ['worker_fixture']


@pytest.mark.parametrize('tool,arguments', [
    ('read_file', {'path': 'src/app.py'}),
    ('run_check', {'command_id': 'pytest'}),
])
def test_successful_observation_loops_are_bounded_even_when_check_returns_failure(worker_fixture, monkeypatch, tool, arguments):
    if tool == 'run_check':
        async def failed_check(request):
            return {'status': 'fail', 'command_id': request.check.command_id, 'exit_code': 1}
        monkeypatch.setattr(worker_fixture['dispatcher'], 'dispatch', failed_check)
    step = ScriptedResponse(action_json('tool', name=tool, arguments=arguments))
    provider, worker = _worker(worker_fixture, (step,) * 16)
    with pytest.raises(WorkerLimitError, match='identical observation'):
        asyncio.run(worker.run(cancel=CancellationToken()))
    assert len(provider.requests) == len(worker.audit_records) == 3
    assert all(exchange.tool_result.ok for exchange in worker.audit_records)
    if tool == 'run_check':
        assert all(exchange.tool_result.value['status'] == 'fail' for exchange in worker.audit_records)


def test_mutation_gives_observation_calls_a_new_source_budget(worker_fixture):
    read = ScriptedResponse(action_json('tool', name='read_file', arguments={'path': 'src/app.py'}))
    session = worker_fixture['session']
    patch = ScriptedResponse(action_json('tool', name='apply_patch', arguments={
        'expected_source_hash': session.current_source_hash,
        'edits': [{'path': 'src/new.py', 'operation': 'create', 'content': 'value = 42\n'}],
    }))
    complete = ScriptedResponse(action_json('complete', summary='created',
        changed_paths=['src/new.py'], requested_check_ids=[], risks=[]))
    provider, worker = _worker(worker_fixture, (read, read, patch, read, read, complete))
    assert asyncio.run(worker.run(cancel=CancellationToken())).completion.summary == 'created'
    assert len(provider.requests) == 6


def test_completion_paths_are_bound_to_verified_workspace_changes(worker_fixture):
    session = worker_fixture['session']
    patch = ScriptedResponse(action_json('tool', name='apply_patch', arguments={
        'expected_source_hash': session.current_source_hash,
        'edits': [{'path': 'src/new.py', 'operation': 'create', 'content': 'value = 42\n'}],
    }))
    omitted = ScriptedResponse(action_json('complete', summary='created',
        changed_paths=[], requested_check_ids=[], risks=[]))
    provider, worker = _worker(worker_fixture, (patch, omitted))
    with pytest.raises(ActionValidationError, match='changed-path declaration'):
        asyncio.run(worker.run(cancel=CancellationToken()))
    expected = provider.requests[1].response_schema['anyOf'][-1]['properties']['changed_paths']['const']
    assert expected == ['src/new.py']
    assert len(worker.audit_records) == 2


def test_completion_schema_uses_current_state_after_a_reverted_patch(worker_fixture):
    executor, session = worker_fixture['executor'], worker_fixture['session']
    original = worker_fixture['workspace'] / 'src' / 'app.py'
    original_hash = hashlib.sha256(original.read_bytes()).hexdigest()

    async def patch(content, preimage):
        request = ToolRequest(call_id=uuid4(), operation_id=session.operation_id,
            session_id=session.session_id, attempt_id=session.attempt_id,
            source_hash=session.current_source_hash, name='apply_patch', arguments={
                'expected_source_hash': session.current_source_hash,
                'edits': [{'path': 'src/app.py', 'operation': 'update',
                           'preimage_sha256': preimage, 'content': content}],
            })
        result = await executor.execute(request, session)
        assert result.ok, result

    asyncio.run(patch('def value():\n    return 2\n', original_hash))
    changed = asyncio.run(executor.response_schema(session, allow_completion=True))
    assert changed['anyOf'][-1]['properties']['changed_paths']['const'] == ['src/app.py']
    updated_hash = hashlib.sha256(original.read_bytes()).hexdigest()
    asyncio.run(patch('def value():\n    return 1\n', updated_hash))
    restored = asyncio.run(executor.response_schema(session, allow_completion=True))
    assert restored['anyOf'][-1]['properties']['changed_paths']['const'] == []


@pytest.mark.parametrize('allowed', [(), ('pytest',), ('pytest', 'ruff')])
def test_completion_check_grammar_uses_only_approved_bounded_ids(allowed):
    registry = ToolRegistry()
    original = registry.schema_bytes()
    schema = registry.worker_response_schema(allow_completion=True, source_hash='a' * 64,
                                             allowed_check_ids=allowed)
    requested = schema['anyOf'][-1]['properties']['requested_check_ids']
    assert requested['maxItems'] == len(allowed)
    if allowed:
        assert requested['items']['enum'] == list(allowed)
    else:
        assert requested['const'] == []
    assert registry.schema_bytes() == original


@pytest.mark.parametrize('requested', [[], ['pytest'], ['task.storage.storage']])
def test_completion_check_validation_does_not_trust_provider_grammar(worker_fixture, requested):
    provider, worker = _worker(worker_fixture, [ScriptedResponse(action_json('complete',
        summary='Finished', changed_paths=[], requested_check_ids=requested, risks=[]))])
    if requested == ['task.storage.storage']:
        with pytest.raises(ActionValidationError, match='unapproved check'):
            asyncio.run(worker.run(cancel=CancellationToken()))
        assert worker.audit_records[-1].outcome.value == 'rejected'
    elif requested == ['pytest']:
        with pytest.raises(ActionValidationError, match='check declaration'):
            asyncio.run(worker.run(cancel=CancellationToken()))
        assert worker.audit_records[-1].outcome.value == 'rejected'
    else:
        assert asyncio.run(worker.run(cancel=CancellationToken())).completion.requested_check_ids == tuple(requested)
    assert len(provider.requests) == 1
    assert worker_fixture['dispatcher'].requests == []


def tool_branch(schema, name):
    return next(branch for branch in schema['anyOf'] if branch['properties'].get('name', {}).get('const') == name)


def test_patch_grammar_excludes_the_flat_arguments_observed_in_live_failure():
    registry = ToolRegistry()
    schema = registry.worker_response_schema(allow_completion=False, source_hash='a' * 64)
    arguments = tool_branch(schema, 'apply_patch')['properties']['arguments']
    assert set(arguments['required']) == {'expected_source_hash', 'edits'}
    assert arguments['additionalProperties'] is False
    assert arguments['properties']['expected_source_hash']['const'] == 'a' * 64
    assert 'path' not in arguments['properties'] and 'content' not in arguments['properties']
    assert arguments['properties']['edits']['items'] == {'$ref': '#/$defs/PatchEdit'}


def test_patch_generation_preserves_create_update_delete_evidence_requirements():
    schema = ToolRegistry().worker_response_schema(allow_completion=True, source_hash='b' * 64)
    variants = schema['$defs']['PatchEdit']['anyOf']
    create, update, delete = variants
    assert [item['properties']['operation']['const'] for item in variants] == ['create', 'update', 'delete']
    assert create['properties']['preimage_sha256']['const'] is None and 'content' in create['required']
    assert update['properties']['preimage_sha256']['pattern'] == '^[0-9a-f]{64}$'
    assert {'preimage_sha256', 'content'}.issubset(update['required'])
    assert 'preimage_sha256' in delete['required'] and delete['properties']['content']['const'] is None
    assert all(item['additionalProperties'] is False for item in variants)


def test_all_seven_tool_names_bind_their_own_argument_schema_and_completion_gate():
    registry = ToolRegistry()
    original = registry.schema_bytes()
    schema = registry.worker_response_schema(allow_completion=False, source_hash='a' * 64)
    assert len(schema['anyOf']) == 7
    for tool in registry.schemas():
        arguments = tool_branch(schema, tool.name)['properties']['arguments']
        assert arguments['additionalProperties'] is False
        assert set(arguments['properties']) == set(tool.arguments_schema['properties'])
        assert arguments.get('required', []) == tool.arguments_schema.get('required', [])
    completed = registry.worker_response_schema(allow_completion=True, source_hash='b' * 64)
    assert len(completed['anyOf']) == 8
    assert completed['anyOf'][-1]['properties']['action']['const'] == 'complete'
    assert set(completed['anyOf'][-1]['required']) == {'action', 'summary', 'changed_paths', 'requested_check_ids', 'risks'}
    assert registry.schema_bytes() == original
    assert len(json.dumps(completed).encode()) < 256 * 1024
    assert 'shell' not in {branch['properties'].get('name', {}).get('const') for branch in completed['anyOf']}


def test_read_candidates_and_checks_come_from_verified_broker_state(worker_fixture):
    executor, session = worker_fixture['executor'], worker_fixture['session']
    schema = asyncio.run(executor.response_schema(session, allow_completion=False))
    paths = tool_branch(schema, 'read_file')['properties']['arguments']['properties']['path']['enum']
    assert 'src/app.py' in paths and 'missing.py' not in paths
    directories = tool_branch(schema, 'list_directory')['properties']['arguments']['properties']['path']['enum']
    assert '' in directories and 'src' in directories and 'missing' not in directories
    searches = tool_branch(schema, 'search_code')['properties']['arguments']['properties']['path']['enum']
    assert set(searches) == set(paths + directories)
    checks = tool_branch(schema, 'run_check')['properties']['arguments']['properties']['command_id']['enum']
    assert checks == list(session.allowed_check_ids)
    patch = tool_branch(schema, 'apply_patch')['properties']['arguments']['properties']
    assert patch['expected_source_hash']['const'] == session.current_source_hash


def test_empty_repository_has_no_impossible_read_file_generation_branch():
    schema = ToolRegistry().worker_response_schema(allow_completion=False, source_hash='a' * 64,
                                                   existing_paths=(), allowed_check_ids=())
    names = {branch['properties']['name']['const'] for branch in schema['anyOf']}
    assert 'read_file' not in names and 'run_check' not in names and 'apply_patch' in names


def test_readonly_files_cannot_be_generated_as_patch_preimages():
    schema = ToolRegistry().worker_response_schema(allow_completion=False, source_hash='a' * 64,
        write_scope=('src/expense/amounts.py', 'tests/test_amounts.py'),
        existing_file_hashes={'tests/test_baseline.py': 'b' * 64})
    variants = schema['$defs']['PatchEdit']['anyOf']
    assert len(variants) == 1 and variants[0]['properties']['operation']['const'] == 'create'
    pattern = variants[0]['properties']['path']['pattern']
    assert re.fullmatch(pattern, 'src/expense/amounts.py')
    assert not re.fullmatch(pattern, 'tests/test_baseline.py')
    assert not re.fullmatch(pattern, 'src/expense/amountsXpy')


def test_update_and_delete_generation_bind_exact_verified_writable_preimages():
    schema = ToolRegistry().worker_response_schema(allow_completion=False, source_hash='a' * 64,
        write_scope=('src',), existing_file_hashes={'src/app.py': 'b' * 64, 'validation/test_app.py': 'c' * 64})
    variants = schema['$defs']['PatchEdit']['anyOf']
    assert len(variants) == 3
    for variant in variants[1:]:
        assert variant['properties']['path']['const'] == 'src/app.py'
        assert variant['properties']['preimage_sha256']['const'] == 'b' * 64
