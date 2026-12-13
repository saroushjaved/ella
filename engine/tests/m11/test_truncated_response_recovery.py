"""Output caps reject partial actions but retain the existing bounded repair path."""
import asyncio
import hashlib
from uuid import uuid4

from localforge.domain.attempt import AttemptKind, FailureClass
from localforge.domain.task import TaskStatus
from localforge.models import FinishReason, ScriptedInferenceProvider, ScriptedResponse
from localforge.tools.workspace import scan_workspace
from tests.m10.test_runtime import _runtime
from tests.m11.test_repair_context import action

pytest_plugins = ('tests.m10.test_runtime',)


def test_truncated_response_preserves_accepted_work_and_uses_existing_retry(project_state, fake_guest):
    state = project_state
    task = state.task.model_copy(update={'id': uuid4(), 'status': TaskStatus.PENDING,
        'integrated_sha': None, 'version': 0, 'active_attempt_id': None})
    state.store.create_task(task)
    runtime = _runtime(state)
    conductor = runtime.conductor

    def provider(_task, attempt):
        root = runtime.state_root / 'worker-inputs' / attempt.id.hex
        source = scan_workspace(root).source_hash
        if attempt.ordinal == 1:
            responses = [action('tool', name='apply_patch', arguments={
                'expected_source_hash': source, 'edits': [{'operation': 'create',
                    'path': 'src/cli.py', 'content': 'VALUE = 42\n'}]}),
                ScriptedResponse('{"action":"tool","name":"apply_patch","arguments":',
                    finish_reason=FinishReason.LENGTH)]
        else:
            assert attempt.ordinal == 2 and attempt.kind is AttemptKind.LOCAL_REPAIR
            content = (root / 'src/cli.py').read_bytes()
            assert content == b'VALUE = 42\n'
            responses = [action('tool', name='read_file', arguments={'path': 'src/cli.py', 'max_bytes': 1024}),
                action('tool', name='apply_patch', arguments={'expected_source_hash': source,
                    'edits': [{'operation': 'update', 'path': 'src/cli.py',
                        'preimage_sha256': hashlib.sha256(content).hexdigest(), 'content': 'VALUE = 43\n'}]}),
                *(action('tool', name='run_check', arguments={'command_id': check})
                    for check in ('pytest', 'compileall', 'ruff')),
                action('complete', summary='Repaired', changed_paths=['src/cli.py'],
                    requested_check_ids=['compileall', 'pytest', 'ruff'], risks=[])]
        return ScriptedInferenceProvider(responses)

    conductor.provider_factory = provider

    async def scenario():
        first = conductor.prepare(state.store.get_task(task.id))
        assert await conductor.run_one(state.project.id, first) is None
        failed = state.store.get_attempt(first.ticket.attempt_id)
        assert failed.failure_class is FailureClass.IMPLEMENTATION
        assert state.store.get_task(task.id).status is TaskStatus.PENDING
        second = conductor.prepare(state.store.get_task(task.id))
        assert (second.worker_root / 'src/cli.py').read_bytes() == b'VALUE = 42\n'
        result = await conductor.run_one(state.project.id, second)
        assert result is not None
        assert state.store.get_task(task.id).status is TaskStatus.INTEGRATED
        assert state.store.database.fetch_one('SELECT count(*) FROM attempts WHERE task_id=?',
            (str(task.id),))[0] == 2

    asyncio.run(scenario())
