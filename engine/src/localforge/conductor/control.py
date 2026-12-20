"""Conductor-owned command dispatch, version checks and durable receipts."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from pydantic import ValidationError

from localforge.conductor.ipc import ControlRequest, ControlResponse
from localforge.conductor.owner_lock import StateRootOwner
from localforge.conductor.reducer import PlanCompiler
from localforge.domain.project import (
    Project,
    ProjectProfile,
    ProjectStatus,
    SupervisorPolicySnapshot,
    validate_project_transition,
)
from localforge.domain.task import TaskStatus
from localforge.errors import ConcurrentUpdateError, LocalForgeError
from localforge.models.protocol import PlanAction
from localforge.observability.events import EventAppender, EventDraft
from localforge.observability.reports import ReportService, render_summary
from localforge.persistence.store import StateStore
from localforge.profiles import build_python_profile
from localforge.repository.manager import RepositoryManager
from localforge.scheduler import derive_ready
from localforge.serialization import canonical_json_bytes

READ_COMMANDS = frozenset({'status', 'inspect', 'failures', 'report', 'projects'})


def _error_code(exc: Exception, fallback: str) -> str:
    if isinstance(exc, ConcurrentUpdateError):
        return 'stale_project_version'
    code = getattr(exc, 'code', None)
    return code if isinstance(code, str) and re.fullmatch(r'[a-z][a-z0-9_]{0,63}', code) else fallback


class ControlError(LocalForgeError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


class ControlService:
    """The CLI never acquires a database writer or repository manager."""

    def __init__(self, *, store: StateStore, owner: StateRootOwner,
                 runtime_factory=None, settings=None, profile=None, plan_compiler=None) -> None:
        if not owner.held:
            raise ControlError('owner_required')
        from localforge.config import Settings
        self.store, self.owner = store, owner
        self.root = owner.state_root
        self.session_id = uuid4()
        self.settings = settings or Settings()
        self.runtime_factory = runtime_factory
        self.profile = profile or build_python_profile()
        self.plan_compiler = plan_compiler or PlanCompiler()
        self.reports = ReportService(store, self.root)
        self._lock = asyncio.Lock()
        self._jobs: dict[UUID, asyncio.Task] = {}
        self._conductors: dict[UUID, object] = {}
        self._control_jobs: set[asyncio.Task] = set()
        self._planning_cancelled: set[UUID] = set()
        self._stop_requests: dict[UUID, str] = {}
        self._closing = False
        # Accepted work belonged to the dead owner. Retain its identity, but
        # never report it as running or replay it in a new session.
        for row in self.store.database.fetch_all(
            "SELECT * FROM control_operations WHERE status IN ('pending','accepted')"
        ):
            interrupted = ControlRequest(operation_id=UUID(row['id']), command=row['command'],
                project_id=UUID(row['project_id']) if row['project_id'] else None)
            self._receipt(self._failure(interrupted, 'operation_interrupted'))

    async def handle(self, request: ControlRequest) -> ControlResponse:
        # Revalidate mutable nested JSON at the conductor trust boundary.
        request = ControlRequest.model_validate_json(request.model_dump_json())
        if not self.owner.held:
            return self._failure(request, 'owner_required')
        if self._closing and request.command not in READ_COMMANDS:
            return self._failure(request, 'conductor_stopping')
        if request.command in READ_COMMANDS:
            try:
                return self._read(request)
            except (ControlError, LocalForgeError, ValueError) as exc:
                return self._failure(request, _error_code(exc, 'invalid_request'))
        async with self._lock:
            digest = hashlib.sha256(canonical_json_bytes(request)).hexdigest()
            existing = self.store.database.fetch_one(
                'SELECT * FROM control_operations WHERE id=?', (str(request.operation_id),),
            )
            if existing:
                if existing['request_hash'] != digest:
                    return self._failure(request, 'operation_conflict')
                if existing['response_json']:
                    return ControlResponse.model_validate_json(existing['response_json'])
                return self._failure(request, 'operation_interrupted')
            now = datetime.now(UTC).isoformat()
            with self.store.database.transaction() as tx:
                tx.execute('''INSERT INTO control_operations
                    (id,request_hash,command,project_id,session_id,status,created_at,updated_at)
                    VALUES (?,?,?,?,?,'pending',?,?)''',
                    (str(request.operation_id), digest, request.command,
                     str(request.project_id) if request.project_id else None,
                     str(self.session_id), now, now))
            try:
                response = await self._mutate(request)
            except (LocalForgeError, ValueError, OSError, ValidationError) as exc:
                response = self._failure(request, _error_code(exc, 'invalid_request'))
            except Exception:  # noqa: BLE001 - safe typed failure at the control boundary
                # Keep the transport free of exception strings and secrets.
                response = self._failure(request, 'operation_failed')
            self._receipt(response)
            return response

    def _receipt(self, response: ControlResponse) -> None:
        with self.store.database.transaction() as tx:
            tx.execute('''UPDATE control_operations SET project_id=?,status=?,
                response_json=?,updated_at=? WHERE id=?''',
                (str(response.project_id) if response.project_id else None, response.status,
                 response.model_dump_json(), datetime.now(UTC).isoformat(),
                 str(response.operation_id)))

    def _project(self, request: ControlRequest, *, version: bool = False) -> Project:
        if request.project_id is None:
            raise ControlError('project_required')
        project = self.store.get_project(request.project_id)
        if project is None:
            raise ControlError('project_not_found')
        if version and request.expected_version != project.version:
            raise ControlError('stale_project_version')
        return project

    @staticmethod
    def _arguments(request: ControlRequest, allowed: set[str]) -> dict:
        if set(request.arguments) - allowed:
            raise ControlError('invalid_arguments')
        return request.arguments

    def _failure(self, request: ControlRequest, code: str) -> ControlResponse:
        project = self.store.get_project(request.project_id) if request.project_id else None
        return ControlResponse(operation_id=request.operation_id, project_id=request.project_id,
            project_version=project.version if project else None, status='failed', error_type=code)

    def _response(self, request: ControlRequest, project: Project, *,
                  status: str = 'completed', result: dict | None = None) -> ControlResponse:
        return ControlResponse(operation_id=request.operation_id, project_id=project.id,
            project_version=project.version, status=status, result=result or {})

    def _read(self, request: ControlRequest) -> ControlResponse:
        if request.command == 'projects':
            if request.project_id is not None or request.expected_version is not None or request.arguments:
                raise ControlError('invalid_arguments')
            rows = self.store.database.fetch_all('''SELECT id,status,version,profile,updated_at
                FROM projects ORDER BY updated_at DESC,id LIMIT 101''')
            projects = [dict(row) for row in rows[:100]]
            return ControlResponse(operation_id=request.operation_id, status='completed',
                result={'projects': projects, 'has_more': len(rows) > 100})
        project = self._project(request)
        allowed = ({'operation_id', 'task_id', 'desktop_review'} if request.command == 'inspect'
                   else {'limit'} if request.command == 'failures' else set())
        arguments = self._arguments(request, allowed)
        if request.command == 'inspect' and 'desktop_review' in arguments:
            if len(arguments) != 1 or arguments['desktop_review'] is not True:
                raise ControlError('invalid_arguments')
            from localforge.conductor.desktop_review import inspect_plan
            return self._response(request, project, result=inspect_plan(self.store, project))
        if request.command == 'inspect' and 'task_id' in arguments:
            if len(arguments) != 1 or type(arguments['task_id']) is not str:
                raise ControlError('invalid_arguments')
            task_id = UUID(arguments['task_id'])
            if task_id.version != 4:
                raise ControlError('invalid_arguments')
            task = self.store.get_task(task_id)
            if task is None or task.project_id != project.id:
                raise ControlError('task_not_found')
            result = {'task': task.model_dump(mode='json', include={
                'id', 'project_id', 'parent_id', 'kind', 'priority', 'status', 'version',
                'write_scope', 'dependency_ids', 'validation_policy', 'base_sha',
                'candidate_sha', 'integrated_sha', 'active_attempt_id'})}
            return self._response(request, project, result=result)
        if request.command == 'inspect' and arguments:
            operation = UUID(arguments['operation_id'])
            row = self.store.database.fetch_one('''SELECT id,command,project_id,status,
                response_json FROM control_operations WHERE id=? AND project_id=?''',
                (str(operation), str(project.id)))
            if not row:
                raise ControlError('operation_not_found')
            result = dict(row)
            result['response'] = json.loads(result.pop('response_json')) if row['response_json'] else None
            return self._response(request, project, result=result)
        report = self.reports.status(project.id)
        if request.command == 'report':
            artifact = self.reports.persist_report(project.id)
            result = {'summary': render_summary(artifact.report),
                      'artifact': artifact.artifact.model_dump(mode='json')}
        elif request.command == 'failures':
            limit = arguments.get('limit', 100)
            if type(limit) is not int or not 1 <= limit <= 100:
                raise ControlError('invalid_arguments')
            document = report.model_dump(mode='json')
            result = {key: value for key, value in document.items() if 'failure' in key or 'escalation' in key}
            result['verification_results'] = [entry for entry in document['verification_results']
                                              if entry['status'] != 'pass']
            omitted = {}
            for key, value in result.items():
                if isinstance(value, list):
                    omitted[key] = len(value) - min(len(value), limit)
                    result[key] = value[:limit]
            result['omitted_details'] = omitted
        else:
            result = {'report': report.model_dump(mode='json'), 'summary': render_summary(report)}
            if request.command == 'status':
                rows = self.store.database.fetch_all('''SELECT id,command,status,response_json
                    FROM control_operations WHERE project_id=? ORDER BY created_at DESC,id LIMIT 20''',
                    (str(project.id),))
                result['operations'] = [{
                    'operation_id': row['id'], 'command': row['command'], 'status': row['status'],
                    'error_type': json.loads(row['response_json']).get('error_type') if row['response_json'] else None
                } for row in rows]
        return self._response(request, project, result=result)

    async def _mutate(self, request: ControlRequest) -> ControlResponse:
        if request.command in {'init', 'build'}:
            if request.command == 'build' and any(not job.done() for job in self._jobs.values()):
                raise ControlError('conductor_busy')
            allowed = {'repository', 'objective', 'profile', 'create_repo', 'enable_supervisor', 'budget_override', 'plan'}
            if request.command == 'init':
                allowed.add('reviewed_head')
            arguments = self._arguments(request, allowed)
            if 'reviewed_head' in arguments and (
                    set(arguments) != {'repository', 'objective', 'reviewed_head'}
                    or type(arguments['reviewed_head']) is not str
                    or not re.fullmatch(r'[a-f0-9]{40}(?:[a-f0-9]{24})?', arguments['reviewed_head'])):
                raise ControlError('invalid_arguments')
            project = await self._init(request, arguments)
            if request.command == 'init':
                return self._response(request, project)
            self._start_job(project.id, request, plan=arguments.get('plan'), build=True)
            return self._response(request, project, status='accepted')
        project = self._project(request, version=True)
        if request.command not in {'pause', 'cancel'} and any(
            not job.done() for identity, job in self._jobs.items() if identity != project.id
        ):
            raise ControlError('conductor_busy')
        if (project.id in self._jobs and not self._jobs[project.id].done()
            and request.command not in {'pause', 'cancel'}):
            raise ControlError('project_busy')
        if request.command == 'plan':
            arguments = self._arguments(request, {'plan'})
            if project.status is not ProjectStatus.DRAFT:
                raise ControlError('plan_already_frozen')
            if 'plan' in arguments:
                self._apply_plan(project, PlanAction.model_validate_json(json.dumps(arguments['plan'])))
                return self._response(request, self.store.get_project(project.id))
            self._start_job(project.id, request, planning=True)
            return self._response(request, project, status='accepted')
        self._arguments(request, set())
        if request.command in {'run', 'resume'}:
            if project.status not in {ProjectStatus.READY, ProjectStatus.RUNNING,
                                      ProjectStatus.VERIFYING, ProjectStatus.PAUSED, ProjectStatus.PAUSING}:
                raise ControlError('project_not_runnable')
            # The receipt acknowledges a queued recovery operation. Scheduling
            # and model loading remain gated by its eventual durable result.
            self._start_job(project.id, request)
            return self._response(request, project, status='accepted')
        conductor = self._conductors.get(project.id)
        prior_job = self._jobs.get(project.id)
        if (request.command == 'cancel' and project.status is ProjectStatus.DRAFT
            and prior_job is not None and not prior_job.done()):
            # Cancel the planning operation without inventing a DRAFT ->
            # CANCELLED transition. A version bump fences any late proposal.
            self._planning_cancelled.add(project.id)
            updated = project.model_copy(update={'version': project.version + 1,
                'updated_at': max(datetime.now(UTC), project.updated_at)})
            self.store.save_project(updated, expected_version=project.version)
            if conductor is not None:
                conductor._cancel.cancel('planning operation cancelled')
            self._queue_drain(request, project.id, prior_job)
            return self._response(request, updated, status='accepted',
                result={'planning_operation_cancelled': True, 'project_status': 'draft'})
        if request.command == 'pause':
            if project.status not in {ProjectStatus.RUNNING, ProjectStatus.VERIFYING}:
                raise ControlError('project_not_running')
            if conductor:
                conductor.pause(project.id, expected_project_version=project.version)
            else:
                self._transition(project, ProjectStatus.PAUSING)
                self._transition(self.store.get_project(project.id), ProjectStatus.PAUSED)
            self._stop_requests[project.id] = 'pause'
        elif request.command == 'cancel':
            if conductor:
                conductor.cancel(project.id, expected_project_version=project.version)
            else:
                self._transition(project, ProjectStatus.CANCELLED)
            self._stop_requests[project.id] = 'cancel'
            with self.store.database.transaction() as tx:
                tx.execute("UPDATE tasks SET status='cancelled',version=version+1 WHERE project_id=? AND status IN ('pending','blocked')",
                           (str(project.id),))
        else:
            raise ControlError('invalid_command')
        project = self.store.get_project(project.id)
        self._event(project, 'control_' + request.command, {'operation_id': str(request.operation_id)})
        if prior_job is not None and not prior_job.done():
            self._queue_drain(request, project.id, prior_job)
            return self._response(request, project, status='accepted')
        return self._response(request, project)

    def _queue_drain(self, request, project_id, prior_job):
        task = asyncio.create_task(self._finish_control(request, project_id, prior_job))
        self._control_jobs.add(task)
        task.add_done_callback(self._control_jobs.discard)

    async def _finish_control(self, request, project_id, prior_job):
        await asyncio.gather(prior_job, return_exceptions=True)
        project = self.store.get_project(project_id)
        if self._jobs.get(project_id) is prior_job and project.status is ProjectStatus.PAUSING:
            project = self._transition(project, ProjectStatus.PAUSED)
        self._event(project, 'control_drained', {'operation_id': str(request.operation_id)})
        self._receipt(self._response(request, project))

    async def _init(self, request: ControlRequest, arguments: dict) -> Project:
        if request.project_id is not None or request.expected_version is not None:
            raise ControlError('invalid_arguments')
        if type(arguments.get('repository')) is not str or type(arguments.get('objective')) is not str:
            raise ControlError('repository_and_objective_required')
        if not arguments['objective'].strip() or len(arguments['objective'].strip()) > 16_384:
            raise ControlError('invalid_objective')
        for flag in ('create_repo', 'enable_supervisor'):
            if flag in arguments and type(arguments[flag]) is not bool:
                raise ControlError('invalid_arguments')
        repository = Path(arguments['repository'])
        if not repository.is_absolute():
            raise ControlError('absolute_repository_required')
        profile = ProjectProfile(arguments.get('profile', 'python_cli'))
        policy_snapshot = {'python_policy_hash': self.profile.policy_hash}
        model_spec = getattr(self.runtime_factory,'model_spec',None)
        if model_spec is not None:
            policy_snapshot['local_model_profile_sha256'] = model_spec.fingerprint
        environment_selector = getattr(self.runtime_factory, 'environment_hash_for', None)
        if environment_selector is not None:
            policy_snapshot['sandbox_runtime_hash'] = environment_selector(profile)
        from localforge.config import ProjectBudgetOverride
        override = ProjectBudgetOverride.model_validate(arguments.get('budget_override', {}))
        supervisor = self.settings.supervisor
        limits = {name: min(value, getattr(supervisor, name)) for name, value in
                  override.model_dump(exclude_none=True, exclude={'schema_version'}).items()}
        supervisor_policy = SupervisorPolicySnapshot(enabled=arguments.get('enable_supervisor', False),
            max_guided_repairs_per_task=supervisor.max_guided_repairs_per_task,
            automatic=supervisor.automatic, **{name: limits.get(name, getattr(supervisor, name)) for name in (
                'max_calls_per_project', 'max_input_tokens_per_call',
                'max_output_tokens_per_call', 'max_project_cost_usd')})
        # A project uses its own external state subtree; Git never shares SQLite's root.
        project_id = request.operation_id
        project_root = self.root / 'projects' / project_id.hex
        manager = RepositoryManager(repository, project_root)
        ref = f'refs/localforge/{project_id.hex}/integration'
        admission = await asyncio.to_thread(manager.admit,
            create_repo=arguments.get('create_repo', False), integration_ref=ref,
            reviewed_head=arguments.get('reviewed_head'))
        now = datetime.now(UTC)
        project = Project(id=project_id, objective=arguments['objective'],
            repository_path=str(repository.resolve()), profile=profile,
            initial_sha=admission.initial_sha, integration_tip=admission.integration_tip,
            integration_ref=ref, plan_version=1, architecture_hash='0' * 64,
            policy_snapshot=policy_snapshot,
            supervisor_policy=supervisor_policy,
            status=ProjectStatus.DRAFT, version=0, created_at=now, updated_at=now)
        self.store.create_project(project)
        self._event(project, 'project_initialized', {'operation_id': str(request.operation_id)})
        return project

    def _apply_plan(self, project: Project, proposal: PlanAction) -> None:
        compiled = self.plan_compiler.compile(project, proposal,
            allowed_check_ids=self.profile.command_ids)
        plan = proposal.model_dump(mode='json')
        plan['canonical_task_ids'] = [str(task.id) for task in compiled.tasks]
        plan['human_rescued_task_ids'] = []
        plan['frontier_assisted_task_ids'] = []
        updated = project.model_copy(update={'status': ProjectStatus.READY,
            'plan_version': project.plan_version + 1, 'version': project.version + 1,
            'architecture_hash': hashlib.sha256(canonical_json_bytes(proposal)).hexdigest(),
            'updated_at': max(datetime.now(UTC), project.updated_at)})
        with self.store.database.transaction() as tx:
            self.store.save_project(updated, expected_version=project.version, plan=plan, transaction=tx)
            remaining = list(compiled.tasks)
            saved = set()
            while remaining:
                ready = [task for task in remaining if set(task.dependency_ids) <= saved]
                if not ready:
                    raise ControlError('invalid_plan_graph')
                for task in ready:
                    self.store.create_task(task,
                        dependencies=tuple(item for item in compiled.dependencies if item.task_id == task.id),
                        transaction=tx)
                    saved.add(task.id)
                    remaining.remove(task)
        self._event(updated, 'plan_frozen', {'canonical_task_ids': plan['canonical_task_ids']})

    def _transition(self, project: Project, target: ProjectStatus) -> Project:
        validate_project_transition(project.status, target)
        updated = project.model_copy(update={'status': target, 'version': project.version + 1,
            'updated_at': max(datetime.now(UTC), project.updated_at)})
        self.store.save_project(updated, expected_version=project.version)
        return updated

    def _event(self, project: Project, kind: str, payload: dict) -> None:
        EventAppender(self.store.database).append(EventDraft(event_id=uuid4(), project_id=project.id,
            entity_type='project', entity_id=project.id, event_type=kind,
            entity_version=project.version, occurred_at=datetime.now(UTC), payload=payload, redacted=True))

    def _runtime(self, project: Project):
        if self.runtime_factory is None:
            raise ControlError('runtime_not_configured')
        return self.runtime_factory(project, self)

    def _start_job(self, project_id: UUID, request: ControlRequest, *,
                   runtime=None, plan=None, build=False, planning=False) -> None:
        if any(not job.done() for job in self._jobs.values()) or self._control_jobs:
            raise ControlError('conductor_busy')
        self._stop_requests.pop(project_id, None)
        self._planning_cancelled.discard(project_id)
        self._jobs[project_id] = asyncio.create_task(self._job(project_id, request,
            runtime=runtime, plan=plan, build=build, planning=planning))

    async def _job(self, project_id: UUID, request: ControlRequest, *,
                   runtime=None, plan=None, build=False, planning=False) -> None:
        try:
            project = self.store.get_project(project_id)
            if self._closing:
                raise ControlError('conductor_stopping')
            if project_id in self._planning_cancelled or project_id in self._stop_requests:
                raise ControlError('operation_cancelled' if (
                    project_id in self._planning_cancelled
                    or self._stop_requests.get(project_id) == 'cancel'
                ) else 'operation_paused')
            runtime = runtime or self._runtime(project)
            self._conductors[project_id] = runtime.conductor
            if planning or build:
                proposal = (PlanAction.model_validate_json(json.dumps(plan)) if plan is not None
                            else await runtime.plan(project))
                # Pause/cancel never lets a late planner overwrite a changed project.
                latest = self.store.get_project(project_id)
                if latest.version != project.version or latest.status is not ProjectStatus.DRAFT:
                    raise ControlError('stale_project_version')
                self._apply_plan(latest, proposal)
                if planning:
                    self._receipt(self._response(request, self.store.get_project(project_id)))
                    return
                project = self.store.get_project(project_id)
            if not planning:
                await runtime.recover(project)
                project = self.store.get_project(project_id)
                if self._closing or project_id in self._stop_requests:
                    if project.status is ProjectStatus.PAUSING:
                        self._transition(project, ProjectStatus.PAUSED)
                    self._receipt(self._response(request, self.store.get_project(project_id)))
                    return
                if project.status is ProjectStatus.CANCELLED:
                    self._receipt(self._response(request, project))
                    return
                if project.status is ProjectStatus.PAUSING:
                    project = self._transition(project, ProjectStatus.PAUSED)
                if project.status is ProjectStatus.PAUSED:
                    project = self._transition(project, ProjectStatus.RUNNING)
            await runtime.ready()
            conductor = runtime.conductor
            self._conductors[project_id] = conductor
            project = self.store.get_project(project_id)
            if self._closing or project_id in self._stop_requests:
                if project.status is ProjectStatus.PAUSING:
                    self._transition(project, ProjectStatus.PAUSED)
                self._receipt(self._response(request, self.store.get_project(project_id)))
                return
            if project.status is ProjectStatus.CANCELLED:
                self._receipt(self._response(request, project))
                return
            if project.status is ProjectStatus.READY:
                self._transition(project, ProjectStatus.RUNNING)
            while True:
                project = self.store.get_project(project_id)
                if self._closing or project.status in {ProjectStatus.PAUSING, ProjectStatus.CANCELLED}:
                    break
                rows = self.store.database.fetch_all(
                    'SELECT id FROM tasks WHERE project_id=? ORDER BY priority DESC,id', (str(project_id),))
                tasks = tuple(self.store.get_task(UUID(row['id'])) for row in rows)
                if tasks and all(task.status is TaskStatus.INTEGRATED for task in tasks):
                    if project.status is ProjectStatus.RUNNING:
                        project = self._transition(project, ProjectStatus.VERIFYING)
                    passed = await runtime.final_verify(project)
                    latest = self.store.get_project(project_id)
                    if latest.status is ProjectStatus.VERIFYING:
                        self._transition(latest, ProjectStatus.SUCCEEDED if passed else ProjectStatus.FAILED)
                    break
                ready = derive_ready(tasks)
                if not ready:
                    if hasattr(runtime, 'escalate'):
                        await runtime.escalate(project, tasks)
                    # A validated, explicitly enabled decision may have made one
                    # bounded repair ready. Read durable state before pausing.
                    refreshed = tuple(self.store.get_task(task.id) for task in tasks)
                    if derive_ready(refreshed):
                        continue
                    project = self.store.get_project(project_id)
                    self._event(project, 'project_blocked', {'reason': 'no_safe_ready_task'})
                    if project.status is ProjectStatus.RUNNING:
                        self._transition(project, ProjectStatus.PAUSING)
                    break
                # One decode/Sandbox/integration slot, two logical workers stay bounded.
                from localforge.scheduler.scheduler import scopes_conflict
                selected = [ready[0]]
                if conductor.logical_workers == 2:
                    selected.extend(next(([other] for other in ready[1:]
                        if not scopes_conflict(ready[0], other)), []))
                prepared = [await asyncio.to_thread(conductor.prepare, task) for task in selected]
                outcomes = await asyncio.gather(*(conductor.run_one(project_id, item) for item in prepared),
                                               return_exceptions=True)
                from localforge.conductor.service import ConductorReport
                from localforge.conductor.desktop_review import record_publication
                for outcome in outcomes:
                    if isinstance(outcome, ConductorReport):
                        record_publication(self.store, outcome)
                for outcome in outcomes:
                    if isinstance(outcome, BaseException):
                        raise outcome
            project = self.store.get_project(project_id)
            if project.status is ProjectStatus.PAUSING:
                conductor.finish_pause(project_id)
            self.reports.persist_report(project_id)
            self._receipt(self._response(request, self.store.get_project(project_id)))
        except Exception as exc:  # noqa: BLE001 - background failures become durable safe receipts
            project = self.store.get_project(project_id)
            code = ('operation_cancelled' if project_id in self._planning_cancelled
                    else _error_code(exc, 'execution_failed'))
            # A failed job has drained its prepared workers, but close() cannot
            # see it after finally removes the conductor. Leave runnable state
            # explicitly paused so a later resume performs recovery first.
            if project.status in {ProjectStatus.RUNNING, ProjectStatus.VERIFYING}:
                project = self._transition(project, ProjectStatus.PAUSING)
            if project.status is ProjectStatus.PAUSING:
                project = self._transition(project, ProjectStatus.PAUSED)
            self._event(project, 'operation_failed', {'operation_id': str(request.operation_id), 'error_type': code})
            self._receipt(self._failure(request.model_copy(update={'project_id': project_id}), code))
        finally:
            self._conductors.pop(project_id, None)

    async def close(self) -> None:
        self.begin_shutdown()
        draining_ids = tuple(self._conductors)
        if self._jobs:
            await asyncio.gather(*self._jobs.values(), return_exceptions=True)
        if self._control_jobs:
            await asyncio.gather(*self._control_jobs, return_exceptions=True)
        for project_id in draining_ids:
            project = self.store.get_project(project_id)
            if project.status in {ProjectStatus.RUNNING, ProjectStatus.VERIFYING}:
                project = self._transition(project, ProjectStatus.PAUSING)
            if project.status is ProjectStatus.PAUSING:
                self._transition(project, ProjectStatus.PAUSED)

    def begin_shutdown(self) -> None:
        self._closing = True
        for conductor in self._conductors.values():
            conductor._cancel.cancel('conductor stopping')
