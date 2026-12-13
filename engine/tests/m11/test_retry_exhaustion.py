"""Rejected final candidates must not leave an unclaimable ready-task loop."""

from __future__ import annotations

import asyncio
from pathlib import Path
from uuid import UUID, uuid4

from localforge.domain.attempt import Attempt, AttemptKind, AttemptStatus, FailureClass
from localforge.domain.project import ProjectStatus
from localforge.domain.task import TaskStatus
from localforge.persistence.sqlite import SQLiteStore
from localforge.persistence.store import StateStore
from localforge.scheduler import ClaimInput, Scheduler
from tests.m7.test_plan_scheduler import NOW, _compiled, _draft, _project
from tests.m10.test_control import _freeze, _request, _Runtime

pytest_plugins = ('tests.m10.test_control',)


def _seed_exhausted_history(store, task, root: Path) -> None:
    previous = None
    for ordinal, kind in enumerate((AttemptKind.INITIAL, AttemptKind.LOCAL_REPAIR,
                                     AttemptKind.REVIEW_REPAIR), 1):
        attempt = Attempt(id=uuid4(), task_id=task.id, ordinal=ordinal, kind=kind,
            previous_attempt_id=previous, base_sha=task.base_sha,
            input_manifest_hash='c' * 64, workspace_path=str(root / f'old-{ordinal}'),
            session_id=uuid4(), status=AttemptStatus.PASSED,
            failure_class=FailureClass.INTEGRATION, failure_fingerprint='d' * 64,
            created_at=NOW, started_at=NOW, finished_at=NOW)
        store.create_attempt(attempt)
        previous = attempt.id


def test_exhausted_pending_integration_task_is_blocked_without_another_attempt(tmp_path: Path) -> None:
    database = SQLiteStore(tmp_path / 'state')
    try:
        store = StateStore(database)
        project = _project(tmp_path / 'repo')
        store.create_project(project)
        task = _compiled(project, _draft('one', 'src/one.py')).tasks[0]
        store.create_task(task)
        _seed_exhausted_history(store, task, tmp_path)
        ticket = ClaimInput('c' * 64, tmp_path / 'unused', uuid4(), uuid4(), project.integration_tip)
        scheduler = Scheduler(store, session_id=uuid4(), claim_inputs={task.id: ticket})

        assert scheduler.claim_ready(project.id, 1) == ()
        blocked = store.get_task(task.id)
        assert blocked.status is TaskStatus.BLOCKED
        assert blocked.active_attempt_id is None
        assert blocked.version == task.version + 1
        assert store.database.fetch_one('SELECT count(*) FROM attempts')[0] == 3
        assert scheduler.claim_ready(project.id, 1) == ()
        assert store.get_task(task.id) == blocked
        assert not (tmp_path / 'unused').exists()
    finally:
        database.close()


def test_quiescent_blocked_project_finishes_its_receipt_in_paused_state(control) -> None:
    service, store, _, _ = control

    async def scenario():
        frozen = await _freeze(control)
        rows = store.database.fetch_all('SELECT id FROM tasks WHERE project_id=? ORDER BY priority DESC',
                                        (str(frozen.project_id),))
        base = store.get_task(UUID(rows[0]['id']))
        store.save_task(base.model_copy(update={'status': TaskStatus.BLOCKED, 'version': base.version + 1}),
                        store.get_task_dependencies(base.id), expected_version=base.version)
        runtime = _Runtime(service)
        service.runtime_factory = lambda project, owner: runtime
        request = _request('run', project=frozen.project_id, version=frozen.project_version)
        assert (await service.handle(request)).status == 'accepted'
        await service._jobs[frozen.project_id]
        receipt = await service.handle(request)
        assert receipt.status == 'completed'
        assert store.get_project(frozen.project_id).status is ProjectStatus.PAUSED
        assert runtime.calls == ['recover', 'ready', 'finish_pause']
        assert not service._conductors
        version = store.get_project(frozen.project_id).version
        assert (await service.handle(request)) == receipt
        assert store.get_project(frozen.project_id).version == version

    asyncio.run(scenario())


def test_exhausted_saved_history_does_not_repeat_control_preparation(control) -> None:
    service, store, _, _ = control

    async def scenario():
        frozen = await _freeze(control)
        row = store.database.fetch_one('SELECT id FROM tasks WHERE project_id=? ORDER BY priority DESC',
                                       (str(frozen.project_id),))
        base = store.get_task(UUID(row['id']))
        _seed_exhausted_history(store, base, service.root)
        runtime = _Runtime(service)

        async def run_one(project_id, task):
            runtime.calls.append('run_one')
            project = store.get_project(project_id)
            ticket = ClaimInput('c' * 64, service.root / 'unused-ticket', uuid4(), uuid4(),
                                project.integration_tip)
            assert Scheduler(store, session_id=uuid4(), claim_inputs={task.id: ticket}).claim_ready(
                project_id, 1) == ()

        runtime.conductor.run_one = run_one
        service.runtime_factory = lambda project, owner: runtime
        request = _request('run', project=frozen.project_id, version=frozen.project_version)
        try:
            assert (await service.handle(request)).status == 'accepted'
            await asyncio.wait_for(asyncio.shield(service._jobs[frozen.project_id]), timeout=5)
            assert (await service.handle(request)).status == 'completed'
            assert store.get_task(base.id).status is TaskStatus.BLOCKED
            assert store.get_project(frozen.project_id).status is ProjectStatus.PAUSED
            assert runtime.calls == ['recover', 'ready', 'prepare', 'run_one', 'finish_pause']
            assert store.database.fetch_one('SELECT count(*) FROM attempts')[0] == 3
            assert not (service.root / 'unused-ticket').exists()
        finally:
            await service.close()

    asyncio.run(scenario())
