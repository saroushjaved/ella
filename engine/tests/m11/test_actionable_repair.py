"""Diagnostic admission and bounded, exact writable repair targets."""
import asyncio
import hashlib
import json
from uuid import uuid4

import pytest

from localforge.agents import Reviewer
from localforge.conductor.feedback import compact_repair_items, with_reviewer_feedback
from localforge.context.budget import canonical_json_bytes
from localforge.domain.execution import PreviousAttemptItem, ReviewResult
from localforge.errors import ActionValidationError
from localforge.models import CancellationToken, ScriptedInferenceProvider, ScriptedResponse
from tests.m5.conftest import action_json, worker_fixture
from tests.m11.test_repair_diagnosis import repair_reviewer

__all__ = ['worker_fixture']
pytest_plugins = ('tests.m10.test_runtime',)


def finding(paths, description='src/app.py: correct the caller using the available API.'):
    return dict(severity='high', description=description, affected_paths=paths)


def response(scope=('src/app.py',), findings=None):
    data = dict(verdict='repair', reasoning='Repair the writable caller.', confidence=1.0,
                findings=[finding(['src/app.py'])] if findings is None else findings)
    if scope is not None:
        data['recommended_repair_scope'] = list(scope)
    return action_json('review', **data)


@pytest.mark.parametrize('scope', [(), None])
def test_diagnostic_empty_or_missing_scope_rejected_without_schema_enforcement(worker_fixture, scope):
    reviewer, provider = repair_reviewer(worker_fixture, response(scope))
    with pytest.raises(ActionValidationError, match='repair scope'):
        asyncio.run(reviewer.review(worker_summary='failed', verification=None, cancel=CancellationToken()))
    assert reviewer.audit_record.outcome.value == 'rejected'
    assert len(provider.requests) == 1


def test_diagnostic_schema_requires_scope(worker_fixture):
    reviewer, provider = repair_reviewer(worker_fixture, response())
    asyncio.run(reviewer.review(worker_summary='failed', verification=None, cancel=CancellationToken()))
    schema = provider.requests[0].response_schema
    assert 'recommended_repair_scope' in schema['required']
    assert schema['properties']['recommended_repair_scope']['minItems'] == 1


@pytest.mark.parametrize('scope,paths,accepted', [
    (('src/app.py',), ['tests/test_app.py', 'src/app.py'], True),
    (('src',), ['tests/test_app.py', 'src/app.py'], True),
    (('src/app.py',), ['src/unrelated.py'], False),
    (('tests',), ['tests/test_app.py'], False),
])
def test_finding_must_connect_to_writable_repair_scope(worker_fixture, scope, paths, accepted):
    reviewer, _ = repair_reviewer(worker_fixture, response(scope, [finding(paths)]))
    if accepted:
        asyncio.run(reviewer.review(worker_summary='failed', verification=None, cancel=CancellationToken()))
    else:
        with pytest.raises(ActionValidationError):
            asyncio.run(reviewer.review(worker_summary='failed', verification=None, cancel=CancellationToken()))


def test_ordinary_pass_keeps_empty_scope_and_findings(worker_fixture):
    provider = ScriptedInferenceProvider([ScriptedResponse(action_json('review', verdict='pass',
        confidence=1.0, findings=[], recommended_repair_scope=[]))])
    reviewer = Reviewer(provider=provider, tool_session=worker_fixture['session'],
        context=worker_fixture['context'], provider_name=provider.provider, model=provider.model,
        max_input_tokens=100000)
    result = asyncio.run(reviewer.review(worker_summary='done', verification=None, cancel=CancellationToken()))
    assert not result.review.findings and not result.review.recommended_repair_scope


@pytest.mark.parametrize('cap', [80, 40, 16])
def test_later_actionable_finding_and_exact_target_survive_compaction(cap):
    target = 'src/' + 'long_target_' * 12 + '.py'
    description = 'src: correct caller using available API. ' + '\u20ac' * 100
    review = ReviewResult.model_validate_json(json.dumps(dict(review_id=str(uuid4()), source_revision='a'*40, verdict='repair',
        findings=[finding(['src/library.py'], 'Read-only dependency diagnosis.'),
                  finding(['src/library.py', target], description)],
        confidence=1.0, recommended_repair_scope=[target, 'src/other.py'],
        reviewer_model='scripted', prompt_version='test')))
    item = PreviousAttemptItem(attempt_id=uuid4(), priority=10, token_estimate=0,
        summary='UNTRUSTED PRIOR ATTEMPT EVIDENCE\n{"failure_class":"implementation"}')
    updated = with_reviewer_feedback((item,), review, source_revision='a'*40,
                                    write_scope=(target, 'src/other.py'))
    evidence = json.loads(updated[0].summary.split('\nUNTRUSTED LOCAL REVIEW GUIDANCE\n')[1])
    assert evidence['repair_target'] == target
    assert evidence['findings'][0] == description.encode()[:120].decode(errors='ignore')
    assert evidence['findings_omitted'] and evidence['repair_targets_omitted']
    assert evidence['review_sha256'] == hashlib.sha256(canonical_json_bytes(review.model_dump(mode='json'))).hexdigest()
    compacted = compact_repair_items(updated, cap)[0]
    document = json.loads(compacted.summary.split('\n', 1)[1])
    assert document['repair_target'] == target
    assert len(document['review_guidance'].encode()) <= cap
    assert document['review_sha256'] == evidence['review_sha256']
    assert document['repair_targets_omitted'] and document['findings_omitted']
    assert document['evidence_sha256'] == hashlib.sha256(updated[0].summary.encode()).hexdigest()
    assert compacted.attempt_id == item.attempt_id


@pytest.mark.parametrize('trusted_scope', [None, ('src/app.py',)])
def test_legacy_feedback_does_not_invent_targets(trusted_scope):
    review = ReviewResult.model_validate_json(json.dumps(dict(review_id=str(uuid4()),
        source_revision='a'*40, verdict='repair', confidence=1.0,
        findings=[finding(['src/app.py'])], reviewer_model='scripted', prompt_version='legacy')))
    item = PreviousAttemptItem(attempt_id=uuid4(), priority=10, token_estimate=0,
        summary='UNTRUSTED PRIOR ATTEMPT EVIDENCE\n{}')
    updated = with_reviewer_feedback((item,), review, source_revision='a'*40, write_scope=trusted_scope)
    assert 'repair_target' not in updated[0].summary
    for cap in (80, 40, 16):
        assert 'repair_target' not in compact_repair_items(updated, cap)[0].summary


def test_exact_target_has_accurate_no_omission_markers(worker_fixture):
    reviewer, _ = repair_reviewer(worker_fixture, response())
    review = asyncio.run(reviewer.review(worker_summary='failed', verification=None,
                                        cancel=CancellationToken())).review
    item = PreviousAttemptItem(attempt_id=uuid4(), priority=10, token_estimate=0,
        summary='UNTRUSTED PRIOR ATTEMPT EVIDENCE\n{}')
    updated = with_reviewer_feedback((item,), review, source_revision=review.source_revision,
                                    write_scope=worker_fixture['session'].write_scope)
    evidence = json.loads(updated[0].summary.split('\nUNTRUSTED LOCAL REVIEW GUIDANCE\n')[1])
    assert not evidence['repair_targets_omitted'] and not evidence['findings_omitted']
    from localforge.errors import ContextSourceError
    with pytest.raises(ContextSourceError, match='write scope'):
        with_reviewer_feedback((item,), review, source_revision=review.source_revision, write_scope=('other',))


def test_prompt_explains_caller_correction_without_extending_read_only_dependency():
    from localforge.agents.prompts import reviewer_system_prompt, worker_system_prompt
    from localforge.tools import ToolRegistry
    reviewer = reviewer_system_prompt()
    worker = worker_system_prompt(ToolRegistry())
    assert 'corrective action first' in reviewer
    assert 'read-only contracts' in reviewer
    assert 'missing symbols' in worker
    assert 'unchanged contents' in worker
    assert len(worker.encode()) < 3000


def test_conductor_scripted_caller_repair_keeps_dependency_read_only(project_state, fake_guest):
    from tests.m10.test_runtime import _git, _runtime
    from tests.m11.test_repair_context import action, payload
    from localforge.domain.attempt import AttemptKind
    from localforge.domain.task import TaskStatus
    from localforge.sandbox import SandboxCommandStatus
    from localforge.tools.workspace import scan_workspace

    state = project_state
    library = state.repository / 'src/library.py'
    library.parent.mkdir()
    library.write_text('def available():\n    return 7\n', encoding='utf-8')
    _git(state.repository, 'add', '--', 'src/library.py')
    _git(state.repository, 'commit', '--quiet', '-m', 'synthetic dependency')
    tip = _git(state.repository, 'rev-parse', 'HEAD')
    _git(state.repository, 'update-ref', state.project.integration_ref, tip)
    _git(state.repository, 'checkout', '--quiet', '--detach', state.project.initial_sha)
    project = state.project.model_copy(update={'integration_tip': tip, 'version': state.project.version + 1})
    state.store.save_project(project, expected_version=state.project.version)
    state.project = project
    task = state.task.model_copy(update={'id': uuid4(), 'status': TaskStatus.PENDING,
        'base_sha': tip, 'integrated_sha': None, 'version': 0, 'active_attempt_id': None,
        'write_scope': ('src/caller.py',)})
    state.store.create_task(task)
    runtime = _runtime(state)
    workers, reviewers = [], []
    broken = 'from src.library import unavailable\n\ndef value():\n    return unavailable()\n'
    fixed = 'from src.library import available\n\ndef value():\n    return available()\n'

    def worker_provider(task, attempt):
        repairing = attempt.kind is AttemptKind.REVIEW_REPAIR
        fake_guest.status = SandboxCommandStatus.PASS if repairing else SandboxCommandStatus.FAIL
        root = runtime.state_root / 'worker-inputs' / attempt.id.hex
        caller = root / 'src/caller.py'
        edit = dict(operation='update' if caller.exists() else 'create', path='src/caller.py',
                    content=fixed if repairing else broken + f'# attempt {attempt.ordinal}\n')
        steps = []
        if caller.exists():
            edit['preimage_sha256'] = hashlib.sha256(caller.read_bytes()).hexdigest()
            steps.append(action('tool', name='read_file', arguments={'path': 'src/caller.py', 'max_bytes': 1024}))
        steps.extend([
            action('tool', name='apply_patch', arguments={'expected_source_hash': scan_workspace(root).source_hash, 'edits': [edit]}),
            action('tool', name='run_check', arguments={'command_id': 'pytest'}),
            *(action('tool', name='run_check', arguments={'command_id': command}) for command in ('compileall', 'ruff') if repairing),
            action('complete', summary='Corrected caller', changed_paths=['src/caller.py'],
                requested_check_ids=['pytest', 'compileall', 'ruff'] if repairing else ['pytest'], risks=[]),
        ])
        provider = ScriptedInferenceProvider(steps)
        workers.append(provider)
        return provider

    def reviewer_provider(task, attempt):
        provider = ScriptedInferenceProvider([ScriptedResponse(response(('src/caller.py',), [
            finding(['src/library.py'], 'The dependency supplies only its existing API.'),
            finding(['src/library.py', 'src/caller.py'], 'src/caller.py: use available() instead of the unavailable import.'),
        ]))])
        reviewers.append(provider)
        return provider

    runtime.conductor.provider_factory = worker_provider
    runtime.conductor.reviewer_factory = reviewer_provider

    async def run():
        for _ in range(3):
            prepared = runtime.conductor.prepare(state.store.get_task(task.id))
            await runtime.conductor.run_one(state.project.id, prepared)
    asyncio.run(run())
    assert len(workers) == 3 and len(reviewers) == 1
    summary = payload(workers[-1].requests[0])['previous_attempt_items'][0]['summary']
    guidance = json.loads(summary.split('\nUNTRUSTED LOCAL REVIEW GUIDANCE\n')[1])
    assert guidance['repair_target'] == 'src/caller.py'
    assert guidance['findings'][0].startswith('src/caller.py: use available()')
    assert state.store.get_task(task.id).status is TaskStatus.INTEGRATED
    integrated = state.store.get_project(state.project.id).integration_tip
    assert _git(state.repository, 'diff', '--name-only', tip, integrated) == 'src/caller.py'
    assert _git(state.repository, 'show', f'{integrated}:src/caller.py') == fixed.strip()
    assert _git(state.repository, 'show', f'{integrated}:src/library.py') == 'def available():\n    return 7'
    assert fake_guest.requests  # Fake guest; this demonstrates plumbing, not code execution or model skill.
    from tests.m11.test_worker_finish import finish_only
    assert finish_only(workers[-1].requests[-1])
