"""Worker finish is still subject to fresh frozen-source and integration checks."""

from __future__ import annotations

import asyncio
from uuid import uuid4

import pytest

from localforge.domain.attempt import FailureClass
from localforge.domain.task import TaskStatus
from localforge.models import ScriptedInferenceProvider
from localforge.sandbox import SandboxCommandStatus
from localforge.tools.workspace import scan_workspace
from tests.m10.test_runtime import _runtime
from tests.m11.test_repair_context import action

pytest_plugins = ('tests.m10.test_runtime',)


@pytest.mark.parametrize('fail_stage', [None, 'frozen', 'integration'])
def test_worker_finish_retains_frozen_and_integration_verification(project_state, fake_guest, fail_stage):
    state = project_state
    task = state.task.model_copy(update={'id': uuid4(), 'status': TaskStatus.PENDING,
        'integrated_sha': None, 'version': 0, 'active_attempt_id': None})
    state.store.create_task(task)
    runtime = _runtime(state)
    providers = []

    def provider(task, attempt):
        root = runtime.state_root / 'worker-inputs' / attempt.id.hex
        result = ScriptedInferenceProvider([
            action('tool', name='apply_patch', arguments={
                'expected_source_hash': scan_workspace(root).source_hash,
                'edits': [{'operation': 'create', 'path': 'src/cli.py',
                           'content': 'def main():\n    return 42\n'}]}),
            action('tool', name='run_check', arguments={'command_id': 'pytest'}),
            action('tool', name='run_check', arguments={'command_id': 'compileall'}),
            action('tool', name='run_check', arguments={'command_id': 'ruff'}),
            action('complete', summary='Created CLI', changed_paths=['src/cli.py'],
                requested_check_ids=['compileall', 'pytest', 'ruff'], risks=[]),
        ])
        providers.append(result)
        return result

    def status():
        fail_at = {'frozen': 4, 'integration': 5}.get(fail_stage)
        fake_guest.status = (SandboxCommandStatus.FAIL if len(fake_guest.requests) == fail_at
                             else SandboxCommandStatus.PASS)

    fake_guest.on_run = status
    runtime.conductor.provider_factory = provider

    async def scenario():
        prepared = runtime.conductor.prepare(state.store.get_task(task.id))
        return await runtime.conductor.run_one(state.project.id, prepared)

    result = asyncio.run(scenario())
    terminal = providers[0].requests[-1].response_schema['anyOf']
    assert len(terminal) == 1 and terminal[0]['properties']['action']['const'] == 'complete'
    assert len(fake_guest.requests) == (4 if fail_stage == 'frozen' else 5)
    current = state.store.get_task(task.id)
    if fail_stage is None:
        assert result is not None and current.status is TaskStatus.INTEGRATED
    else:
        assert result is None and current.status is TaskStatus.PENDING
        assert current.integrated_sha is None
        assert runtime.manager.read_ref(state.project.integration_ref) == state.project.integration_tip
        if fail_stage == 'frozen':
            attempt = state.store.get_attempt(providers[0].requests[0].attempt_id)
            assert attempt.failure_class is FailureClass.VERIFICATION
