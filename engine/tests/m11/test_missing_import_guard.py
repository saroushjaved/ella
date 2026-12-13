"""Missing modules imported by approved tests are created before other work."""

from __future__ import annotations

import asyncio
import hashlib
from collections import deque

import pytest

from localforge.agents import WorkerSession
from localforge.conductor.inspection import required_import_creates
from localforge.errors import ActionValidationError, ExchangeValidationError
from localforge.models import (
    AuditOutcome,
    CancellationToken,
    ScriptedInferenceProvider,
    ScriptedResponse,
)
from localforge.profiles import build_python_profile
from localforge.repository.exchange import SnapshotEntry, build_snapshot_manifest
from tests.m5.conftest import (
    ATTEMPT_ID,
    NOW,
    OPERATION_ID,
    PROJECT_ID,
    REVISION,
    SESSION_ID,
    TASK_ID,
    action_json,
    worker_fixture,
)

__all__ = ['worker_fixture']


def _fixture_with_imports(worker_fixture, imports: str):
    source = worker_fixture['source']
    workspace = worker_fixture['workspace']
    for root in (source, workspace):
        (root / 'tests/test_app.py').write_text(imports, encoding='utf-8')
    entries = tuple(SnapshotEntry(
        path=path.relative_to(source).as_posix(),
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        byte_length=path.stat().st_size,
    ) for path in sorted(source.rglob('*')) if path.is_file())
    manifest = build_snapshot_manifest(
        operation_id=OPERATION_ID, project_id=PROJECT_ID, task_id=TASK_ID,
        attempt_id=ATTEMPT_ID, source_revision=REVISION, root_path=source.resolve(),
        entries=entries, created_at=NOW,
    )
    fixture = dict(worker_fixture)
    fixture['session'] = fixture['executor'].open_session(
        operation_id=OPERATION_ID, session_id=SESSION_ID, attempt_id=ATTEMPT_ID,
        source_revision=REVISION, workspace_root=workspace.resolve(),
        baseline_manifest=manifest, write_scope=('src', 'tests'),
        allowed_check_ids=('pytest',), check_manifest=build_python_profile(),
    )
    return fixture


class DynamicScriptedProvider(ScriptedInferenceProvider):
    def __init__(self, actions):
        super().__init__(())
        self.actions = deque(actions)

    async def complete(self, request, *, cancel):
        self._steps.append(ScriptedResponse(self.actions.popleft()(request)))
        return await super().complete(request, cancel=cancel)


def _worker(fixture, actions, *, required_tool_names=()):
    provider = DynamicScriptedProvider(actions)
    session = fixture['session']
    worker = WorkerSession(
        provider=provider, broker=fixture['executor'], tool_session=session,
        context=fixture['context'], provider_name=provider.provider, model=provider.model,
        max_input_tokens=100_000, max_turns=12, request_timeout_seconds=2,
        required_read_paths=('tests/test_app.py',), required_tool_names=required_tool_names,
        required_import_creates=required_import_creates(
            session.baseline_manifest, ('tests/test_app.py',), session.write_scope,
        ),
    )
    return provider, worker


def _read(_request):
    return action_json('tool', name='read_file', arguments={
        'path': 'tests/test_app.py', 'max_bytes': 1024,
    })


def _create(path, content):
    return lambda request: action_json('tool', name='apply_patch', arguments={
        'expected_source_hash': request.source_hash,
        'edits': [{'operation': 'create', 'path': path, 'content': content}],
    })


def _allowed_paths(request):
    branch, = request.response_schema['anyOf']
    assert branch['properties']['name']['const'] == 'apply_patch'
    edits = branch['properties']['arguments']['properties']['edits']
    assert edits['minItems'] == edits['maxItems'] == 1
    return {item['properties']['path']['const']
        for item in request.response_schema['$defs']['PatchEdit']['anyOf']}


def test_multiple_missing_imports_are_created_before_normal_tools(worker_fixture):
    fixture = _fixture_with_imports(worker_fixture,
        'import pytest\nfrom src.alpha import value_a\nfrom src.beta import value_b\n')
    provider, worker = _worker(fixture, [
        _read,
        _create('src/alpha.py', 'value_a = 1\n'),
        _create('src/beta.py', 'value_b = 2\n'),
        lambda _request: action_json('tool', name='run_check', arguments={'command_id': 'pytest'}),
        lambda _request: action_json('complete', summary='Created both modules',
            changed_paths=['src/alpha.py', 'src/beta.py'], requested_check_ids=['pytest'], risks=[]),
    ], required_tool_names=('apply_patch', 'run_check'))

    result = asyncio.run(worker.run(cancel=CancellationToken()))

    assert _allowed_paths(provider.requests[1]) == {'src/alpha.py', 'src/beta.py'}
    assert _allowed_paths(provider.requests[2]) == {'src/beta.py'}
    assert {branch['properties'].get('name', {}).get('const')
        for branch in provider.requests[3].response_schema['anyOf']} >= {'git_diff', 'run_check'}
    assert result.completion.changed_paths == ('src/alpha.py', 'src/beta.py')
    assert (fixture['workspace'] / 'src/alpha.py').read_text() == 'value_a = 1\n'
    assert (fixture['workspace'] / 'src/beta.py').read_text() == 'value_b = 2\n'
    assert len(fixture['dispatcher'].requests) == 1


def test_copied_test_cannot_create_a_self_importing_module(worker_fixture):
    fixture = _fixture_with_imports(worker_fixture, 'from src.alpha import value\n')
    provider, worker = _worker(fixture, [
        _read,
        _create('src/alpha.py', 'from src.alpha import value\n'),
        _create('src/alpha.py', 'value = 1\n'),
        lambda _request: action_json('complete', summary='Implemented value',
            changed_paths=['src/alpha.py'], requested_check_ids=[], risks=[]),
    ])

    result = asyncio.run(worker.run(cancel=CancellationToken()))
    assert result.completion.changed_paths == ('src/alpha.py',)
    assert _allowed_paths(provider.requests[2]) == {'src/alpha.py'}
    assert worker.audit_records[1].tool_result.error_class == 'patch_rejected'
    assert not worker.audit_records[1].tool_result.ok
    assert worker.audit_records[1].tool_result.stderr == (
        'A new Python module cannot import itself. Define the symbols '
        'used by the acceptance test; do not copy the test into the module.')
    assert (fixture['workspace'] / 'src/alpha.py').read_text() == 'value = 1\n'


@pytest.mark.parametrize('bypass', [
    lambda _request: action_json('tool', name='git_diff', arguments={}),
    lambda _request: action_json('tool', name='run_check', arguments={'command_id': 'pytest'}),
    _create('tests/test_extra.py', 'def test_extra(): pass\n'),
    lambda request: action_json('tool', name='apply_patch', arguments={
        'expected_source_hash': request.source_hash,
        'edits': [
            {'operation': 'create', 'path': 'src/alpha.py', 'content': 'value = 1\n'},
            {'operation': 'create', 'path': 'tests/test_extra.py', 'content': 'def test_extra(): pass\n'},
        ],
    }),
    lambda _request: action_json('complete', summary='Skipped source',
        changed_paths=[], requested_check_ids=[], risks=[]),
], ids=['diff', 'check', 'test-only-patch', 'mixed-patch', 'complete'])
def test_provider_cannot_bypass_missing_import_creation(worker_fixture, bypass):
    fixture = _fixture_with_imports(worker_fixture, 'from src.alpha import value\n')
    provider, worker = _worker(fixture, [_read, bypass])

    with pytest.raises(ActionValidationError, match='create missing imported source'):
        asyncio.run(worker.run(cancel=CancellationToken()))

    assert _allowed_paths(provider.requests[1]) == {'src/alpha.py'}
    assert worker.audit_records[1].outcome is AuditOutcome.REJECTED
    assert worker.audit_records[1].tool_request is None
    assert fixture['dispatcher'].requests == []
    assert not (fixture['workspace'] / 'src/alpha.py').exists()
    assert not (fixture['workspace'] / 'tests/test_extra.py').exists()


def test_pinned_test_change_fails_before_inference(worker_fixture):
    fixture = _fixture_with_imports(worker_fixture, 'from src.alpha import value\n')
    (fixture['source'] / 'tests/test_app.py').write_text('from src.beta import value\n', encoding='utf-8')
    with pytest.raises(ExchangeValidationError):
        _worker(fixture, [_read])


def _delete(path):
    def action(request):
        variants = request.response_schema['$defs']['PatchEdit']['anyOf']
        variant = next(item for item in variants
            if item['properties']['operation']['const'] == 'delete'
            and item['properties']['path'].get('const') == path)
        return action_json('tool', name='apply_patch', arguments={
            'expected_source_hash': request.source_hash,
            'edits': [{'operation': 'delete', 'path': path,
                'preimage_sha256': variant['properties']['preimage_sha256']['const']}],
        })
    return action


@pytest.mark.parametrize('inherited', [False, True])
def test_deleted_imported_module_rearms_creation_gate_and_survives_rejected_copy(
    worker_fixture, inherited,
):
    path = 'src/app.py' if inherited else 'src/alpha.py'
    module = path[:-3].replace('/', '.')
    fixture = _fixture_with_imports(worker_fixture, f'from {module} import value\n')
    actions = [_read]
    if not inherited:
        actions.append(_create(path, 'value = 1\n'))
    actions.extend([
        _delete(path),
        _create(path, f'from {module} import value\n'),
        _create(path, 'value = 2\n'),
        lambda _request: action_json('tool', name='run_check', arguments={'command_id': 'pytest'}),
        lambda _request: action_json('complete', summary='Restored implementation',
            changed_paths=[path], requested_check_ids=['pytest'], risks=[]),
    ])
    provider, worker = _worker(fixture, actions, required_tool_names=('apply_patch', 'run_check'))
    result = asyncio.run(worker.run(cancel=CancellationToken()))
    deletion_index = 1 if inherited else 2
    for index in (deletion_index + 1, deletion_index + 2):
        assert _allowed_paths(provider.requests[index]) == {path}
    assert worker.audit_records[deletion_index + 1].tool_result.error_class == 'patch_rejected'
    assert result.completion.changed_paths == (path,)
    assert (fixture['workspace'] / path).read_text() == 'value = 2\n'
    assert len(fixture['dispatcher'].requests) == 1


@pytest.mark.parametrize('bypass', [
    lambda _request: action_json('tool', name='run_check', arguments={'command_id': 'pytest'}),
    lambda _request: action_json('tool', name='read_file', arguments={'path': 'tests/test_app.py'}),
    _create('src/other.py', 'value = 99\n'),
    lambda _request: action_json('complete', summary='Deleted source',
        changed_paths=['src/app.py'], requested_check_ids=[], risks=[]),
], ids=['check', 'observation', 'other-patch', 'complete'])
def test_provider_cannot_bypass_recreation_of_deleted_inherited_module(worker_fixture, bypass):
    fixture = _fixture_with_imports(worker_fixture, 'from src.app import value\n')
    provider, worker = _worker(fixture, [_read, _delete('src/app.py'), bypass])
    with pytest.raises(ActionValidationError, match='create missing imported source'):
        asyncio.run(worker.run(cancel=CancellationToken()))
    assert _allowed_paths(provider.requests[-1]) == {'src/app.py'}
    assert worker.audit_records[-1].tool_request is None
    assert fixture['dispatcher'].requests == []
    assert not (fixture['workspace'] / 'src/app.py').exists()
    assert not (fixture['workspace'] / 'src/other.py').exists()


def test_rejected_noop_does_not_turn_existing_import_into_a_missing_module(worker_fixture):
    fixture = _fixture_with_imports(worker_fixture, 'from src.app import value\n')
    content = (fixture['workspace'] / 'src/app.py').read_text()
    provider, worker = _worker(fixture, [
        _read,
        lambda request: action_json('tool', name='apply_patch', arguments={
            'expected_source_hash': request.source_hash,
            'edits': [{'operation': 'update', 'path': 'src/app.py', 'content': content,
                'preimage_sha256': hashlib.sha256(content.encode()).hexdigest()}],
        }),
        lambda _request: action_json('tool', name='run_check', arguments={'command_id': 'pytest'}),
        lambda _request: action_json('complete', summary='Inspected existing implementation',
            changed_paths=[], requested_check_ids=['pytest'], risks=[]),
    ])
    asyncio.run(worker.run(cancel=CancellationToken()))
    assert worker.audit_records[1].tool_result.error_class == 'patch_rejected'
    assert 'unchanged' in worker.audit_records[1].tool_result.stderr
    assert len(provider.requests[2].response_schema['anyOf']) > 1
    assert (fixture['workspace'] / 'src/app.py').read_text() == content
    assert len(fixture['dispatcher'].requests) == 1


@pytest.mark.parametrize('imports,scope,expected', [
    ('from src.app import value\n', ('src',), {'src/app.py'}),
    ('from src.app import value\n', ('tests',), set()),
    ('import src\n', ('src',), set()),
    ('from external import thing\n', ('src',), set()),
])
def test_exact_existing_targets_keep_scope_and_namespace_boundaries(
    worker_fixture, imports, scope, expected,
):
    fixture = _fixture_with_imports(worker_fixture, imports)
    targets = required_import_creates(fixture['session'].baseline_manifest,
        ('tests/test_app.py',), scope)
    assert targets == {'tests/test_app.py': frozenset(expected)}
