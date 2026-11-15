"""Repair reviewers need the existing scoped implementation, not empty context."""
import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest

from tests.m4.test_context_provider import _attempt, _build, _manifest, _task, _trusted_policy, _write_tree
from localforge.context import ContextBudget, ContextProvider
from localforge.context.bundle import build_context_bundle
from localforge.conductor.service import Conductor
from localforge.domain.attempt import AttemptKind
from localforge.domain.execution import PreviousAttemptItem
from localforge.errors import ActionValidationError, ContextBudgetError
from localforge.errors import InferenceCancelledError
from localforge.agents import Reviewer
from localforge.models import CancellationToken, ScriptedInferenceProvider, ScriptedResponse
from tests.m5.conftest import make_context, action_json, worker_fixture
from tests.m5.test_worker import _worker
from tests.m11.test_worker_finish import check, complete
import hashlib

__all__ = ['worker_fixture']
pytest_plugins = ('tests.m10.test_runtime',)


def test_write_scope_fallback_selects_existing_source_without_explicit_relevance(tmp_path):
    root = tmp_path / 'source'
    files = {'src/app.py': 'def value():\n    return 1\n',
             'src/other.py': 'OTHER = 2\n'}
    _write_tree(root, files)
    manifest = _manifest(root, files)
    task = _task().model_copy(update={'relevant_paths': (), 'relevant_symbols': (),
        'write_scope': ('src/app.py',)})
    bundle = _build(ContextProvider(manifest), task, _attempt(manifest.manifest_hash),
        ContextBudget(input_limit=20_000))
    assert [item.path for item in bundle.file_items] == ['src/app.py']
    assert bundle.file_items[0].content == files['src/app.py']


def test_duplicate_description_is_removed_without_losing_objective(tmp_path):
    root = tmp_path / 'source'
    files = {'src/app.py': 'VALUE = 1\n'}
    _write_tree(root, files)
    manifest = _manifest(root, files)
    task = _task()
    task = task.model_copy(update={'description': task.contract.objective,
        'relevant_paths': ('src/app.py',), 'relevant_symbols': ()})
    bundle = asyncio.run(ContextProvider(manifest).build(task, _attempt(manifest.manifest_hash),
        ContextBudget(input_limit=20_000)))
    assert 'description' not in _trusted_policy(bundle)
    assert bundle.task_contract.objective == task.contract.objective


def prior(previous_id):
    return PreviousAttemptItem(attempt_id=previous_id,
        summary='UNTRUSTED PRIOR ATTEMPT EVIDENCE\n{"failure_class":"implementation","detail":"failed"}',
        priority=10, token_estimate=1)


def test_reviewer_cannot_run_with_required_source_silently_omitted(tmp_path):
    root = tmp_path / 'source'
    files = {'src/app.py': '# ' + 'x' * 4000 + '\n'}
    _write_tree(root, files)
    manifest = _manifest(root, files)
    previous_id = uuid4()
    task = _task().model_copy(update={'relevant_paths': (), 'relevant_symbols': (),
        'write_scope': ('src/app.py',)})
    attempt = _attempt(manifest.manifest_hash, previous_attempt_id=previous_id).model_copy(
        update={'kind': AttemptKind.REVIEW_REPAIR, 'ordinal': 3})
    with pytest.raises(ContextBudgetError, match='review source'):
        asyncio.run(Conductor._repair_context(SimpleNamespace(context_input_limit=2816),
            SimpleNamespace(source=manifest), task, attempt, (prior(previous_id),)))


def test_failed_repair_review_requires_nonempty_findings_even_if_provider_ignores_schema(worker_fixture):
    base = make_context()
    context = build_context_bundle(source_revision=base.source_revision,
        selection_policy_version=base.selection_policy_version, task_contract=base.task_contract,
        instruction_items=base.instruction_items, file_items=base.file_items,
        diff_items=base.diff_items, test_items=base.test_items,
        previous_attempt_items=(prior(uuid4()),), token_budget=10000, estimated_tokens=1000,
        omitted_item_hashes=())
    provider = ScriptedInferenceProvider([ScriptedResponse(action_json('review', verdict='repair',
        findings=[], confidence=1.0, recommended_repair_scope=['src/app.py']))])
    reviewer = Reviewer(provider=provider, tool_session=worker_fixture['session'], context=context,
        provider_name=provider.provider, model=provider.model, max_input_tokens=100000)
    with pytest.raises(ActionValidationError, match='actionable finding'):
        asyncio.run(reviewer.review(worker_summary='Prior attempt failed', verification=None,
            cancel=CancellationToken()))
    schema = provider.requests[0].response_schema
    assert 'findings' in schema['required'] and schema['properties']['findings']['minItems'] == 1


def test_failed_check_requests_diagnosis_before_patch_without_broker_authority(worker_fixture, monkeypatch):
    calls = []
    async def dispatch(request):
        calls.append(request)
        return {'command_id': 'pytest', 'status': 'fail' if len(calls) == 1 else 'pass',
                'exit_code': 1 if len(calls) == 1 else 0}
    monkeypatch.setattr(worker_fixture['dispatcher'], 'dispatch', dispatch)
    session = worker_fixture['session']
    original = (worker_fixture['workspace'] / 'src/app.py').read_bytes()
    patch = ScriptedResponse(action_json('tool', name='apply_patch',
        reasoning='The observed check failed; replace the faulty return value.',
        arguments={'expected_source_hash': session.current_source_hash, 'edits': [
            {'operation': 'update', 'path': 'src/app.py',
             'preimage_sha256': hashlib.sha256(original).hexdigest(),
             'content': 'def value():\n    return 2\n'}]}))
    provider, worker = _worker(worker_fixture, [check(), patch, check(),
        complete(paths=('src/app.py',))], required_check_ids=('pytest',))
    asyncio.run(worker.run(cancel=CancellationToken()))
    branch = next(b for b in provider.requests[1].response_schema['anyOf']
        if b['properties'].get('name', {}).get('const') == 'apply_patch')
    assert 'reasoning' in branch['required']
    fields = list(branch['properties'])
    assert fields.index('reasoning') < fields.index('arguments')
    assert 'reasoning' not in worker.audit_records[1].tool_request.arguments


def test_native_counter_fits_source_without_raising_input_budget(tmp_path):
    root = tmp_path / 'source'
    files = {'src/app.py': '# ' + 'x' * 4000 + '\n'}
    _write_tree(root, files)
    manifest = _manifest(root, files)
    task = _task().model_copy(update={'relevant_paths': (), 'relevant_symbols': (),
        'write_scope': ('src/app.py',)})
    calls = []
    async def count(payload):
        calls.append(payload)
        return 500 + len(payload) // 4
    bundle = asyncio.run(ContextProvider(manifest, token_counter=count).build(
        task, _attempt(manifest.manifest_hash), ContextBudget(input_limit=2816)))
    assert [f.path for f in bundle.file_items] == ['src/app.py']
    assert bundle.file_items[0].content == files['src/app.py']
    assert bundle.token_budget == 2816 and bundle.estimated_tokens <= 2816
    assert calls


@pytest.mark.parametrize('value', [True, None, 0, -1, 1000001])
def test_invalid_native_count_fails_closed(tmp_path, value):
    root = tmp_path / 'source'
    files = {'src/app.py': 'VALUE = 1\n'}
    _write_tree(root, files)
    manifest = _manifest(root, files)
    task = _task().model_copy(update={'relevant_paths': (), 'relevant_symbols': (),
        'write_scope': ('src/app.py',)})
    async def count(payload):
        return value
    with pytest.raises(ContextBudgetError, match='invalid count'):
        asyncio.run(ContextProvider(manifest, token_counter=count).build(
            task, _attempt(manifest.manifest_hash), ContextBudget(input_limit=2816)))


def test_pause_during_context_counting_settles_attempt_without_inference(project_state, fake_guest):
    from tests.m10.test_runtime import _runtime
    from localforge.domain.task import TaskStatus
    from localforge.domain.attempt import AttemptStatus
    state = project_state
    task = state.task.model_copy(update={'id': uuid4(), 'status': TaskStatus.PENDING,
        'integrated_sha': None, 'version': 0, 'active_attempt_id': None})
    state.store.create_task(task)
    conductor = _runtime(state).conductor
    async def cancel_count(payload):
        conductor._cancel.cancel('pause during counting')
        raise InferenceCancelledError('pause during counting')
    conductor.context_token_counter = cancel_count
    prepared = conductor.prepare(task)
    assert asyncio.run(conductor.run_one(state.project.id, prepared)) is None
    assert state.store.get_task(task.id).status is TaskStatus.PENDING
    assert state.store.get_attempt(prepared.ticket.attempt_id).status is AttemptStatus.INTERRUPTED
    assert fake_guest.requests == []
