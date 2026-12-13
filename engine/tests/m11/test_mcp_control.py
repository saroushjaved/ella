from __future__ import annotations

import asyncio
from uuid import UUID, uuid4

import pytest

from tests.m10.test_control import _freeze, _initialize, _request

pytest_plugins = ('tests.m10.test_control',)


def test_task_inspection_is_project_scoped_and_excludes_freeform_text(control):
    service, store, _, _ = control

    async def scenario():
        first, second = await _freeze(control), await _freeze(control)
        task = store.get_task(UUID(store.database.fetch_one(
            'SELECT id FROM tasks WHERE project_id=?', (str(first.project_id),))['id']))
        response = await service.handle(_request('inspect', project=first.project_id,
            arguments={'task_id': str(task.id)}))
        assert response.status == 'completed'
        assert response.result['task']['id'] == str(task.id)
        assert 'contract' not in response.result['task'] and 'description' not in response.result['task']
        for project in (second.project_id,):
            denied = await service.handle(_request('inspect', project=project,
                arguments={'task_id': str(task.id)}))
            assert denied.error_type == 'task_not_found'
        denied = await service.handle(_request('inspect', project=first.project_id,
            arguments={'task_id': str(task.id), 'operation_id': str(uuid4())}))
        assert denied.error_type == 'invalid_arguments'

    asyncio.run(scenario())


@pytest.mark.parametrize('value', [True, 0, -1, 101, '20', 1.5, None])
def test_failure_limits_are_checked_at_conductor_boundary(control, value):
    service, _, _, _ = control

    async def scenario():
        _, project = await _initialize(control)
        result = await service.handle(_request('failures', project=project.project_id,
            arguments={'limit': value}))
        assert result.error_type == 'invalid_arguments'

    asyncio.run(scenario())


def test_budget_override_clamps_all_caps_and_preserves_opt_in(control):
    service, store, _, repository = control

    async def scenario():
        result = await service.handle(_request('init', arguments={'repository': str(repository),
            'objective': 'Bounded project', 'budget_override': {
                'max_calls_per_project': 100, 'max_input_tokens_per_call': 50,
                'max_output_tokens_per_call': 20, 'max_project_cost_usd': 0.25}}))
        assert result.status == 'completed'
        policy = store.get_project(result.project_id).supervisor_policy
        assert policy.max_calls_per_project == service.settings.supervisor.max_calls_per_project
        assert policy.max_input_tokens_per_call == 50 and policy.max_output_tokens_per_call == 20
        assert policy.max_project_cost_usd == 0.25 and not policy.enabled

    asyncio.run(scenario())


def test_status_exposes_safe_operation_receipts(control):
    service, _, _, _ = control

    async def scenario():
        operation, project = await _initialize(control)
        result = await service.handle(_request('status', project=project.project_id))
        assert result.result['operations'] == [{'operation_id': str(operation.operation_id),
            'command': 'init', 'status': 'completed', 'error_type': None}]
        assert 'PRIVATE' not in result.model_dump_json()

    asyncio.run(scenario())


@pytest.mark.parametrize('override', [{'max_calls_per_project': True}, {'automatic': True},
    {'provider': 'responses'}, {'max_project_cost_usd': float('inf')}, None, []])
def test_invalid_budget_override_cannot_admit_repository_or_create_project(control, override):
    service, store, _, repository = control

    async def scenario():
        result = await service.handle(_request('init', arguments={'repository': str(repository),
            'objective': 'Bounded project', 'budget_override': override}))
        assert result.status == 'failed'
        assert store.database.fetch_one('SELECT COUNT(*) FROM projects')[0] == 0
        assert not (service.root / 'projects').exists()

    if isinstance(override, dict) and override.get('max_project_cost_usd') == float('inf'):
        # The control envelope itself refuses nonfinite JSON before dispatch.
        with pytest.raises(ValueError):
            asyncio.run(scenario())
    else:
        asyncio.run(scenario())
