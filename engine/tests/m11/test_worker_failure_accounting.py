"""Model-free red probe for collisions between distinct worker stops."""
import asyncio
import hashlib
import json
import pytest
from uuid import uuid4

from localforge.agents.worker import WorkerSession
from localforge.conductor.feedback import FailureFeedback, feedback_path
from localforge.conductor.recovery_records import read_record
from localforge.domain.attempt import AttemptKind, AttemptStatus, FailureClass
from localforge.domain.task import TaskStatus
from localforge.errors import WorkerLimitError
from localforge.models import ScriptedInferenceProvider
from localforge.tools.workspace import scan_workspace
from tests.m10.test_runtime import _runtime
from tests.m11.test_repair_context import action, payload

pytest_plugins = ('tests.m10.test_runtime',)


@pytest.mark.parametrize('same_reason', [False, True])
def test_distinct_worker_stops_keep_distinct_durable_reasons(project_state, fake_guest, monkeypatch, same_reason):
    state = project_state
    runtime = _runtime(state)
    task = state.task.model_copy(update={'id': uuid4(), 'status': TaskStatus.PENDING,
        'integrated_sha': None, 'version': 0, 'active_attempt_id': None})
    state.store.create_task(task)
    providers = []
    raised = []
    observed = []
    run_worker = WorkerSession.run
    path = 'src/example.py'
    content = 'def label():\n    return "synthetic"\n'

    async def trace_stop(self, **kwargs):
        try:
            return await run_worker(self, **kwargs)
        except WorkerLimitError as exc:
            raised.append(str(exc))
            observed.append([(exchange.tool_request.name, exchange.tool_result.ok,
                              exchange.tool_result.error_class)
                             for exchange in self.audit_records])
            raise

    def scripted_provider(task, attempt):
        root = runtime.state_root / 'worker-inputs' / attempt.id.hex
        read = action('tool', name='read_file', arguments={'path': path, 'max_bytes': 1024})
        if attempt.kind is AttemptKind.INITIAL:
            from localforge.repository.exchange import SnapshotEntry
            from localforge.tools.workspace import source_tree_hash

            tree = scan_workspace(root)
            sha = hashlib.sha256(content.encode()).hexdigest()
            new_entry = SnapshotEntry(path=path, mode='100644', byte_length=len(content.encode()), sha256=sha)
            changed = source_tree_hash((*tree.files, new_entry))
            create = action('tool', name='apply_patch', arguments={'expected_source_hash': tree.source_hash,
                'edits': [{'operation': 'create', 'path': path, 'content': content}]})
            no_op = action('tool', name='apply_patch', arguments={'expected_source_hash': changed,
                'edits': [{'operation': 'update', 'path': path, 'preimage_sha256': sha, 'content': content}]})
            steps = [create, no_op, no_op, no_op]
        else:
            assert (root / path).read_text(encoding='utf-8') == content
            if same_reason:
                sha = hashlib.sha256(content.encode()).hexdigest()
                no_op = action('tool', name='apply_patch', arguments={'expected_source_hash': scan_workspace(root).source_hash,
                    'edits': [{'operation': 'update', 'path': path, 'preimage_sha256': sha, 'content': content}]})
                steps = [read] + [no_op] * 3
            else:
                steps = [read] * 3
        provider = ScriptedInferenceProvider(steps)
        providers.append(provider)
        return provider

    monkeypatch.setattr(WorkerSession, 'run', trace_stop)
    runtime.conductor.provider_factory = scripted_provider

    async def scenario():
        for _ in range(2):
            prepared = runtime.conductor.prepare(state.store.get_task(task.id))
            await runtime.conductor.run_one(state.project.id, prepared)

    asyncio.run(scenario())
    rows = state.store.database.fetch_all('SELECT id FROM attempts WHERE task_id=? ORDER BY ordinal', (str(task.id),))
    from uuid import UUID
    attempts = [state.store.get_attempt(UUID(row['id'])) for row in rows]
    feedback = [read_record(feedback_path(runtime.state_root, attempt.id),
                            'attempt_failure_feedback', FailureFeedback, state_root=runtime.state_root)
                for attempt in attempts]
    inherited = payload(providers[1].requests[0])['previous_attempt_items'][0]['summary']
    print(json.dumps(dict(worker_exceptions=raised, broker_results=observed,
        response_counts=[len(provider.requests) for provider in providers],
        database_fingerprints=[attempt.failure_fingerprint for attempt in attempts],
        feedback_details=[record.detail for record in feedback],
        next_worker_input=json.loads(inherited.split('\n', 1)[1]),
        fake_guest_requests=len(fake_guest.requests), server_started=runtime.shared.server is not None), indent=2))
    assert raised == ['worker repeated an identical failed tool without source progress',
                      ('worker repeated an identical failed tool without source progress' if same_reason else
                       'worker repeated an identical observation without source progress')]
    assert observed == [[('apply_patch', True, None)] + [('apply_patch', False, 'patch_rejected')] * 3,
                        ([('read_file', True, None)] + [('apply_patch', False, 'patch_rejected')] * 3 if same_reason else [('read_file', True, None)] * 3)]
    assert len(attempts) == 2
    assert all(a.status is AttemptStatus.FAILED and a.failure_class is FailureClass.IMPLEMENTATION
               for a in attempts)
    assert not fake_guest.requests and runtime.shared.server is None
    assert (attempts[0].failure_fingerprint == attempts[1].failure_fingerprint) is same_reason
    details = ['WorkerLimitError:repeated_failed_tool',
               'WorkerLimitError:' + ('repeated_failed_tool' if same_reason else 'repeated_observation')]
    assert [record.detail for record in feedback] == details
    assert [a.failure_fingerprint for a in attempts] == [hashlib.sha256(d.encode()).hexdigest() for d in details]
    assert [record.failure_fingerprint for record in feedback] == [a.failure_fingerprint for a in attempts]
    assert json.loads(inherited.split('\n', 1)[1])['detail'] == details[0]
    assert [len(provider.requests) for provider in providers] == [4, 4 if same_reason else 3]
    assert state.store.get_task(task.id).status is TaskStatus.PENDING
    assert state.store.get_task(task.id).active_attempt_id is None



@pytest.mark.parametrize('reason', ['', 'private/path', 'other', 1, []])
def test_invalid_reason_is_rejected(reason):
    with pytest.raises(ValueError, match='unsupported worker limit reason'):
        WorkerLimitError('private exception text', reason=reason)


@pytest.mark.parametrize('output', [False, True])
def test_untagged_limits_keep_legacy_detail(project_state, fake_guest, monkeypatch, output):
    from localforge.errors import InferenceError, WorkerOutputLimitError
    from uuid import UUID
    runtime = _runtime(project_state)
    task = project_state.task.model_copy(update={'id': uuid4(), 'status': TaskStatus.PENDING,
        'integrated_sha': None, 'version': 0, 'active_attempt_id': None})
    project_state.store.create_task(task)
    runtime.conductor.provider_factory = lambda task, attempt: ScriptedInferenceProvider([])
    error_type = WorkerOutputLimitError if output else WorkerLimitError
    error = error_type('PRIVATE/path tool arguments and model text')
    assert isinstance(error, InferenceError) and error.reason is None
    assert str(error) == 'PRIVATE/path tool arguments and model text'
    async def fail(self, **kwargs):
        raise error
    monkeypatch.setattr(WorkerSession, 'run', fail)
    async def scenario():
        await runtime.conductor.run_one(task.project_id, runtime.conductor.prepare(task))
    asyncio.run(scenario())
    row = project_state.store.database.fetch_one('SELECT id FROM attempts WHERE task_id=?', (str(task.id),))
    attempt = project_state.store.get_attempt(UUID(row['id']))
    record = read_record(feedback_path(runtime.state_root, attempt.id),
        'attempt_failure_feedback', FailureFeedback, state_root=runtime.state_root)
    assert record.detail == error_type.__name__
    assert attempt.failure_fingerprint == record.failure_fingerprint == hashlib.sha256(record.detail.encode()).hexdigest()
    assert 'PRIVATE' not in record.model_dump_json()
    assert attempt.status is AttemptStatus.FAILED
    assert not fake_guest.requests and runtime.shared.server is None


def test_reason_fingerprints_preserve_existing_escalation_threshold():
    from localforge.conductor.escalation import ExceptionalEscalation
    from localforge.config import SupervisorSettings
    from types import SimpleNamespace
    from localforge.domain.attempt import AttemptKind
    service = object.__new__(ExceptionalEscalation)
    service.settings = SupervisorSettings(max_local_repairs_before_escalation=2)
    def history(details):
        return tuple(SimpleNamespace(status=AttemptStatus.FAILED, failure_class=FailureClass.IMPLEMENTATION,
            kind=kind, failure_fingerprint=hashlib.sha256(detail.encode()).hexdigest())
            for kind, detail in zip((AttemptKind.INITIAL, AttemptKind.LOCAL_REPAIR, AttemptKind.REVIEW_REPAIR), details))
    failed = 'WorkerLimitError:repeated_failed_tool'
    observation = 'WorkerLimitError:repeated_observation'
    assert service._eligible(history([failed, observation, failed]))
    assert not service._eligible(history([failed] * 3))
    service.settings = SupervisorSettings(max_local_repairs_before_escalation=3)
    assert not service._eligible(history([failed, observation, failed]))
