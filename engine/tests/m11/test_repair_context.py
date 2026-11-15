"""Real conductor retries receive bounded prior evidence and reviewer findings."""

from __future__ import annotations

import asyncio
import hashlib
import json
from uuid import uuid4

import pytest

from localforge.conductor.feedback import (
    IntegrationCheckFailed,
    compact_check,
    compact_repair_items,
    feedback_path,
    previous_attempt_items,
    save_failure_feedback,
    with_reviewer_feedback,
)
from localforge.context.budget import canonical_json_bytes
from localforge.domain.attempt import AttemptKind, AttemptStatus, FailureClass
from localforge.domain.execution import ReviewResult, ReviewVerdict
from localforge.domain.task import TaskStatus
from localforge.errors import ContextSourceError, PersistenceError
from localforge.models import ScriptedInferenceProvider, ScriptedResponse
from localforge.sandbox import SandboxCommandStatus
from localforge.tools.workspace import scan_workspace
from tests.m10.test_runtime import _runtime

pytest_plugins = ('tests.m10.test_runtime',)


def action(action_kind, **fields):
    return ScriptedResponse(json.dumps({'schema_version': 1, 'action': action_kind, **fields}))


def payload(request):
    return json.loads(request.messages[1].content.split('\n', 1)[1])


@pytest.mark.parametrize('reject_omitted_feedback,tight_budget,historical_check', [
    (False, False, False), (False, True, False), (True, False, False), (False, True, True)],
    ids=['repair-delivered', 'compact-evidence-delivered', 'omission-fails-closed', 'historical-check-delivered'])
def test_failed_checks_then_reviewer_guidance_reach_worker_without_granting_authority(
    project_state, fake_guest, reject_omitted_feedback, tight_budget, historical_check,
):
    state = project_state
    task = state.task.model_copy(update={'id': uuid4(), 'status': TaskStatus.PENDING,
        'integrated_sha': None, 'version': 0, 'active_attempt_id': None})
    state.store.create_task(task)
    runtime = _runtime(state)
    workers, reviewers = [], []
    if historical_check:
        original_verify = runtime.conductor.trial_verifier

        def fail_first_integration(trial):
            result = original_verify(trial)
            if len(workers) == 1:
                raise IntegrationCheckFailed(check_evidence(state.project.initial_sha))
            return result

        runtime.conductor.trial_verifier = fail_first_integration

    def worker_provider(task, attempt):
        fake_guest.status = (SandboxCommandStatus.PASS if historical_check or
            attempt.kind is AttemptKind.REVIEW_REPAIR else SandboxCommandStatus.FAIL)
        root = runtime.state_root / 'worker-inputs' / attempt.id.hex
        current = root / 'src/cli.py'
        edit = {'operation': 'update' if current.exists() else 'create', 'path': 'src/cli.py',
                'content': f"def main():\n    return {40 + attempt.ordinal}\n"}
        if current.exists():
            edit['preimage_sha256'] = hashlib.sha256(current.read_bytes()).hexdigest()
        reads = [action('tool', name='read_file', arguments={'path': 'src/cli.py', 'max_bytes': 1024})] if current.exists() else []
        steps = reads + [
            action('tool', name='apply_patch', arguments={'expected_source_hash': scan_workspace(root).source_hash,
                'edits': [edit]}),
            action('tool', name='run_check', arguments={'command_id': 'pytest'}),
            *(action('tool', name='run_check', arguments={'command_id': command})
              for command in ('compileall', 'ruff') if fake_guest.status is SandboxCommandStatus.PASS),
            action('complete', summary='Created CLI', changed_paths=['src/cli.py'],
                requested_check_ids=(['compileall', 'pytest', 'ruff']
                    if fake_guest.status is SandboxCommandStatus.PASS else ['pytest']), risks=[]),
        ]
        if historical_check and attempt.kind is AttemptKind.LOCAL_REPAIR:
            steps.pop()  # Passing the functional check does not repair the earlier lint failure.
        provider = ScriptedInferenceProvider(steps)
        workers.append(provider)
        return provider

    def reviewer_provider(task, attempt):
        provider = ScriptedInferenceProvider([action('review', verdict='repair', confidence=0.9,
            findings=[{'severity': 'high', 'description': 'REPAIR_SENTINEL inspect the failing CLI return value.',
                       'affected_paths': ['src/cli.py']}], recommended_repair_scope=['src'])])
        reviewers.append(provider)
        return provider

    runtime.conductor.provider_factory = worker_provider
    runtime.conductor.reviewer_factory = reviewer_provider

    async def scenario():
        for index in range(3):
            if index == 1 and tight_budget:
                mandatory = payload(workers[0].requests[0])
                # Historical provenance adds an older attempt ID and an explicit label.
                runtime.conductor.context_input_limit = len(canonical_json_bytes(mandatory)) + (
                    1100 if historical_check else 940)
            if index == 2 and reject_omitted_feedback:
                mandatory = payload(workers[1].requests[0])
                mandatory['previous_attempt_items'] = []
                runtime.conductor.context_input_limit = len(canonical_json_bytes(mandatory)) + 100
            current = state.store.get_task(task.id)
            prepared = runtime.conductor.prepare(current)
            report = await runtime.conductor.run_one(state.project.id, prepared)
        assert (report is None) is reject_omitted_feedback

    asyncio.run(scenario())
    if reject_omitted_feedback:
        assert len(workers) == 2 and reviewers == []
        assert state.store.get_task(task.id).status is TaskStatus.BLOCKED
        return
    assert len(workers) == 3 and len(reviewers) == 1
    assert payload(workers[0].requests[0])['previous_attempt_items'] == []
    prior = payload(workers[1].requests[0])['previous_attempt_items']
    assert len(prior) == 1
    assert 'PRIVATE_GUEST_OUTPUT' in prior[0]['summary']
    assert 'evidence_sha256' in prior[0]['summary']
    evidence = json.loads(feedback_path(runtime.state_root, workers[0].requests[0].attempt_id).read_bytes())['document']
    assert evidence['prior_input_manifest_hash'] == state.store.get_attempt(workers[0].requests[0].attempt_id).input_manifest_hash
    assert 'PRIVATE_GUEST_OUTPUT' in reviewers[0].requests[0].messages[1].content
    repaired = payload(workers[2].requests[0])['previous_attempt_items']
    if historical_check:
        assert len(repaired) == 1
        assert 'ruff fail' in repaired[0]['summary']
        assert str(workers[0].requests[0].attempt_id) in repaired[0]['summary']
        assert 'historical_check' in reviewers[0].requests[0].messages[1].content
    assert 'REPAIR_SENTINEL' in repaired[0]['summary']
    if tight_budget:
        assert 'UNTRUSTED COMPACT PRIOR/REVIEW EVIDENCE' in repaired[0]['summary']
    assert repaired[0]['attempt_id'] == str(workers[1].requests[0].attempt_id)
    for provider in workers:
        for request in provider.requests:
            assert 'PRIVATE_GUEST_OUTPUT' not in request.messages[0].content
            assert 'REPAIR_SENTINEL' not in request.messages[0].content
    assert state.store.get_task(task.id).status is TaskStatus.INTEGRATED
    assert state.store.database.fetch_one('SELECT count(*) FROM model_calls')[0] == 0


@pytest.fixture
def prior_case(project_state):
    state = project_state
    previous = state.attempt.model_copy(update={'id': uuid4(), 'ordinal': 2,
        'previous_attempt_id': state.attempt.id,
        'status': AttemptStatus.FAILED, 'kind': AttemptKind.LOCAL_REPAIR,
        'failure_class': FailureClass.IMPLEMENTATION,
        'failure_fingerprint': hashlib.sha256(b'WorkerLimitError').hexdigest()})
    state.store.create_attempt(previous)
    current = previous.model_copy(update={'id': uuid4(), 'ordinal': 3, 'previous_attempt_id': previous.id})
    root = state.owner.state_root
    save_failure_feedback(root, previous, FailureClass.IMPLEMENTATION, 'WorkerLimitError')
    return state, root, previous, current


@pytest.mark.parametrize('field,replacement', [
    ('attempt_id', '10000000-0000-4000-8000-000000000001'),
    ('task_id', '10000000-0000-4000-8000-000000000001'),
    ('prior_base_sha', 'f' * 40), ('prior_input_manifest_hash', 'f' * 64),
    ('failure_fingerprint', 'f' * 64), ('failure_class', 'protocol'),
])
def test_checksummed_feedback_cannot_be_rebound_to_other_source_or_attempt(prior_case, field, replacement):
    state, root, previous, current = prior_case
    path = feedback_path(root, previous.id)
    envelope = json.loads(path.read_bytes())
    envelope['document'][field] = replacement
    envelope['sha256'] = hashlib.sha256(canonical_json_bytes(envelope['document'])).hexdigest()
    path.write_bytes(canonical_json_bytes(envelope))
    with pytest.raises(ContextSourceError, match='source binding'):
        previous_attempt_items(root, state.store, state.task, current)


def test_feedback_checksum_tampering_fails_closed(prior_case):
    state, root, previous, current = prior_case
    path = feedback_path(root, previous.id)
    envelope = json.loads(path.read_bytes())
    envelope['document']['detail'] = 'forged evidence'
    path.write_bytes(canonical_json_bytes(envelope))
    with pytest.raises(PersistenceError, match='checksum'):
        previous_attempt_items(root, state.store, state.task, current)


def test_legacy_missing_feedback_does_not_invent_check_output_and_cross_task_is_rejected(prior_case):
    state, root, previous, current = prior_case
    feedback_path(root, previous.id).unlink()
    items = previous_attempt_items(root, state.store, state.task, current)
    assert '"check_evidence_available":false' in items[0].summary
    assert items[0].failure_fingerprint == previous.failure_fingerprint
    with pytest.raises(ContextSourceError, match='identity'):
        previous_attempt_items(root, state.store, state.task.model_copy(update={'id': uuid4()}), current)


def test_stale_failure_message_does_not_publish_repair_feedback(project_state):
    runtime = _runtime(project_state)
    runtime.conductor._fail(project_state.attempt, project_state.task,
                            FailureClass.IMPLEMENTATION, 'stale failure')
    assert project_state.store.get_attempt(project_state.attempt.id) == project_state.attempt
    assert not feedback_path(runtime.state_root, project_state.attempt.id).exists()


def check_evidence(base_sha):
    return {'command_id': 'ruff', 'status': 'fail', 'exit_code': 1, 'run_id': str(uuid4()),
        'source_tree_sha': base_sha, 'observed_source_hash': 'c' * 64,
        'policy_hash': 'd' * 64, 'environment_image_hash': 'e' * 64,
        'stdout_artifact_sha256': None, 'stderr_artifact_sha256': None,
        'output_excerpt': 'src/cli.py:1:1: F401 unused import PRIVATE_GUEST_OUTPUT', 'output_is_untrusted': True,
        'output_omitted': False}


def integration_history(prior_case):
    state, root, previous, current = prior_case
    detail = 'integration verification did not pass'
    original = state.attempt.model_copy(update={'version': state.attempt.version + 1,
        'failure_class': FailureClass.INTEGRATION,
        'failure_fingerprint': hashlib.sha256(detail.encode()).hexdigest()})
    state.store.save_attempt(original, expected_version=original.version - 1,
                             expected_session_id=original.session_id)
    check = check_evidence(original.base_sha)
    save_failure_feedback(root, original, FailureClass.INTEGRATION, detail, check=check)
    return state, root, original, previous, current


def test_historical_check_survives_non_progress_failure_and_reviewer_guidance(prior_case):
    state, root, original, previous, current = integration_history(prior_case)
    items = previous_attempt_items(root, state.store, state.task, current)
    assert [item.attempt_id for item in items] == [previous.id]
    historical = json.loads(items[0].summary.split('\n', 1)[1])['historical_check']
    assert historical['attempt_id'] == str(original.id)
    assert historical['historical_only'] is True
    assert historical['check']['observed_source_hash'] == 'c' * 64
    assert 'F401' in historical['check']['output_excerpt']
    review = ReviewResult(review_id=uuid4(), reviewer_model='scripted', prompt_version='test',
        verdict=ReviewVerdict.REPAIR, source_revision=current.base_sha,
        findings=(), confidence=0.9, recommended_repair_scope=('src',))
    updated = with_reviewer_feedback(items, review, source_revision=current.base_sha)
    assert 'F401' in updated[0].summary
    for cap in (80, 40, 16):
        compacted = compact_repair_items(updated, cap)
        assert len(compacted) == 1 and 'ruff fail' in compacted[0].summary
        assert str(original.id) in compacted[0].summary


@pytest.mark.parametrize('mutation', ['task', 'base', 'checksum'])
def test_historical_feedback_binding_is_validated(prior_case, mutation):
    state, root, original, previous, current = integration_history(prior_case)
    if mutation == 'checksum':
        path = feedback_path(root, original.id)
        envelope = json.loads(path.read_bytes())
        envelope['document']['detail'] = 'forged output'
        path.write_bytes(canonical_json_bytes(envelope))
    else:
        altered = original.model_copy(update={
            'task_id' if mutation == 'task' else 'base_sha': uuid4() if mutation == 'task' else 'f' * 40})
        # Read-side corruption must fail closed, without changing another task's DB rows.
        get_attempt = state.store.get_attempt
        state.store.get_attempt = lambda identity: altered if identity == original.id else get_attempt(identity)
    with pytest.raises((ContextSourceError, PersistenceError)):
        previous_attempt_items(root, state.store, state.task, current)


def test_missing_older_optional_feedback_does_not_invent_diagnostics(prior_case):
    state, root, original, previous, current = integration_history(prior_case)
    feedback_path(root, original.id).unlink()
    items = previous_attempt_items(root, state.store, state.task, current)
    assert len(items) == 1 and 'historical_check' not in items[0].summary


def test_immediate_check_evidence_supersedes_older_history(prior_case):
    state, root, original, previous, current = integration_history(prior_case)
    feedback_path(root, previous.id).unlink()
    save_failure_feedback(root, previous, previous.failure_class, 'WorkerLimitError',
                          check={**check_evidence(previous.base_sha), 'command_id': 'pytest'})
    feedback_path(root, original.id).write_bytes(b'corrupt older record is not selected')
    items = previous_attempt_items(root, state.store, state.task, current)
    assert 'pytest' in items[0].summary and 'historical_check' not in items[0].summary


def test_compaction_preserves_first_actionable_diagnostic_instead_of_footer():
    output = 'src/cli.py:1:1: F401 unused import\n' + 'Found 5 errors; extra footer text.\n' * 12
    check = compact_check({'stdout_excerpt': output}, observed_source_hash='a' * 64)
    assert check['output_excerpt'].startswith('src/cli.py:1:1: F401')
    assert len(check['output_excerpt'].encode()) <= 320 and check['output_omitted']
