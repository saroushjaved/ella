"""Resumable comparison journal; live execution stays inside the conductor.

Mock results are permanently labeled simulated and cannot satisfy release gates.
Missing measurements stay null. Completed repetitions are immutable and skipped.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from pydantic import UUID4, Field

from localforge.benchmarks.catalog import BenchmarkProject, load_project, manifest_hash
from localforge.benchmarks.operations import operational_qualification
from localforge.benchmarks.preflight import (
    NativePreflightFailed,
    verify_native_prerequisite,
)
from localforge.benchmarks.resources import ResourceSampler
from localforge.benchmarks.telemetry import (
    EventMeasurements,
    collect_event_measurements,
    collect_verification_duration,
)
from localforge.conductor.control import ControlService
from localforge.conductor.ipc import ControlRequest
from localforge.conductor.owner_lock import StateRootOwner
from localforge.conductor.reducer import PlanCompiler
from localforge.conductor.runtime import LocalRuntimeFactory
from localforge.config import RuntimeSettings, Settings
from localforge.domain._base import SchemaModel, Sha256
from localforge.domain.project import ProjectStatus
from localforge.observability.events import EventAppender, EventDraft
from localforge.observability.reports import ProjectReport
from localforge.persistence.sqlite import SQLiteStore
from localforge.persistence.store import StateStore
from localforge.repository.manager import RepositoryManager
from localforge.security import inspect_directory, read_verified_regular_file
from localforge.serialization import canonical_json_bytes


class Configuration(SchemaModel):
    workers: Literal[1, 2]
    slots: Literal[1, 2] = 1
    reviewer: bool
    supervisor: bool

    @property
    def key(self):
        return f'w{self.workers}-s{self.slots}-r{int(self.reviewer)}-a{int(self.supervisor)}'


class TrialMetrics(SchemaModel):
    execution: Literal['live', 'simulated']
    acceptance_success: bool
    executor_sha256: Sha256 | None = None
    settings_sha256: Sha256 | None = None
    project_id: UUID4 | None = None
    canonical_task_ids: tuple[UUID4, ...]
    canonical_count: int = Field(ge=1)
    locally_completed: int | None = Field(default=None, ge=0)
    frontier_assisted: int | None = Field(default=None, ge=0)
    human_rescued: int | None = Field(default=None, ge=0)
    attempts: int = Field(ge=0)
    attempts_per_task: float = Field(ge=0, allow_inf_nan=False)
    wall_clock_seconds: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    local_input_tokens: int | None = Field(default=None, ge=0)
    local_output_tokens: int | None = Field(default=None, ge=0)
    local_latency_ms: int | None = Field(default=None, ge=0)
    local_output_tokens_per_second: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    supervisor_calls: int = Field(ge=0)
    supervisor_input_tokens: int | None = Field(default=None, ge=0)
    supervisor_cached_tokens: int | None = Field(default=None, ge=0)
    supervisor_cache_write_tokens: int | None = Field(default=None, ge=0)
    supervisor_output_tokens: int | None = Field(default=None, ge=0)
    cost_microusd: int | None = Field(default=None, ge=0)
    verification_command_ms: int | None = Field(default=None, ge=0)
    context_compactions: int = Field(default=0, ge=0)
    verification_failures: int = Field(ge=0)
    integration_failures: int = Field(ge=0)
    inference_queue_ms: int | None = Field(default=None, ge=0)
    sandbox_cold_start_ms: int | None = Field(default=None, ge=0)
    malformed_output_rate: float | None = Field(default=None, ge=0, le=1)
    truncated_output_rate: float | None = Field(default=None, ge=0, le=1)
    peak_vram_mib: int | None = Field(default=None, ge=0)
    peak_ram_bytes: int | None = Field(default=None, ge=0)
    peak_cpu_percent: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    minimum_free_vram_mib: int | None = Field(default=None, ge=0)
    host_resource_samples: int = Field(default=0, ge=0)
    resource_measurement_scope: Literal['whole_host_single_gpu_sampled'] = 'whole_host_single_gpu_sampled'
    cancellation_success: bool | None = None
    recovery_success: bool | None = None
    report_sha256: Sha256 | None = None
    report_path: str | None = None
    unavailable_measurements: tuple[str, ...] = ()


class TrialRecord(SchemaModel):
    benchmark_id: str
    fixture_hash: Sha256
    configuration: Configuration
    repetition: int = Field(ge=1, le=100)
    operation_id: UUID4
    execution: Literal['live', 'simulated']
    executor_sha256: Sha256 | None = None
    settings_sha256: Sha256 | None = None
    status: Literal['pending', 'running', 'complete', 'blocked'] = 'pending'
    stage: Literal['new', 'seeded', 'initialized', 'planned', 'running', 'reported'] = 'new'
    project_id: UUID4 | None = None
    started_at: str | None = None
    reason: str | None = Field(default=None, pattern=r'^[a-z][a-z0-9_]{0,63}$')
    result: TrialMetrics | None = None


class PrerequisiteBlocked(Exception):
    def __init__(self, code: str):
        self.code = code


def matrix(*, repetitions=3, two_slots_qualified=False):
    if type(repetitions) is not int or not 3 <= repetitions <= 100:
        raise ValueError('benchmark_repetitions_require_at_least_three')
    configurations = [Configuration(workers=workers, reviewer=reviewer, supervisor=supervisor)
        for workers in (1, 2) for reviewer in (False, True) for supervisor in (False, True)]
    if two_slots_qualified:
        configurations.extend(Configuration(workers=2, slots=2, reviewer=reviewer, supervisor=supervisor)
            for reviewer in (False, True) for supervisor in (False, True))
    return tuple((name, configuration, repetition) for name in ('expense_cli', 'url_shortener', 'job_service')
        for configuration in configurations for repetition in range(1, repetitions + 1))


class Journal:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        inspect_directory(self.root, trusted_root=self.root)

    def directory(self, name, configuration, repetition):
        # Components come only from the pinned catalog and typed configuration.
        load_project(name)
        path = self.root / name / configuration.key / f'r{repetition:03d}'
        path.mkdir(parents=True, exist_ok=True)
        inspect_directory(path, trusted_root=self.root)
        return path

    def write(self, directory: Path, record: TrialRecord):
        directory = directory.resolve()
        if not directory.is_relative_to(self.root):
            raise ValueError('journal_path_escape')
        inspect_directory(directory, trusted_root=self.root)
        data = canonical_json_bytes(record)
        path = directory / 'record.json'
        if path.exists():
            read_verified_regular_file(path, trusted_root=self.root, max_bytes=64 * 1024)
        temporary = directory / (uuid4().hex + '.tmp')
        with temporary.open('xb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)

    def read_or_create(self, name, configuration, repetition, execution):
        project = load_project(name)
        directory = self.directory(name, configuration, repetition)
        path = directory / 'record.json'
        if path.exists():
            data, _, _ = read_verified_regular_file(path, trusted_root=self.root, max_bytes=64 * 1024)
            record = TrialRecord.model_validate_json(data)
            if (record.fixture_hash != manifest_hash(project) or record.configuration != configuration
                or record.repetition != repetition or record.benchmark_id != name or record.execution != execution):
                raise ValueError('benchmark_resume_identity_mismatch')
        else:
            if tuple(directory.iterdir()):
                raise ValueError('benchmark_unjournaled_directory')
            record = TrialRecord(benchmark_id=name, fixture_hash=manifest_hash(project), configuration=configuration,
                repetition=repetition, operation_id=uuid4(), execution=execution)
            self.write(directory, record)
        return project, directory, record

    def read_existing(self, name, configuration, repetition, execution):
        spec = load_project(name)
        directory = self.root / name / configuration.key / f'r{repetition:03d}'
        path = directory / 'record.json'
        if not path.exists():
            return None
        data, _, _ = read_verified_regular_file(path, trusted_root=self.root, max_bytes=64 * 1024)
        record = TrialRecord.model_validate_json(data)
        if (record.fixture_hash != manifest_hash(spec) or record.configuration != configuration
            or record.benchmark_id != name or record.repetition != repetition or record.execution != execution
            or (record.result is not None and (record.result.canonical_task_ids != spec.canonical_task_ids
                or record.result.execution != execution or record.result.canonical_count != len(spec.plan.tasks)))):
            raise ValueError('benchmark_resume_identity_mismatch')
        return record


Executor = Callable[[BenchmarkProject, Configuration, Path, TrialRecord, Callable[[TrialRecord], None]], Awaitable[TrialMetrics]]


class BenchmarkHarness:
    def __init__(self, *, root: Path, executor: Executor, execution: Literal['live', 'simulated'],
                 operations_evidence: Path | None = None):
        self.journal = Journal(root)
        self.executor, self.execution = executor, execution
        self.operations_evidence = operations_evidence

    async def run(self, selections, *, max_trials=None):
        executed, records = 0, []
        with StateRootOwner(self.journal.root / 'suite-owner'):
            for name, configuration, repetition in selections:
                spec, directory, record = self.journal.read_or_create(name, configuration, repetition, self.execution)
                if record.status == 'complete':
                    records.append(record)
                    continue
                if max_trials is not None and executed >= max_trials:
                    break
                executed += 1
                record = record.model_copy(update={'status': 'running', 'reason': None,
                    'started_at': record.started_at or datetime.now(UTC).isoformat()})
                self.journal.write(directory, record)

                def checkpoint(updated, directory=directory):
                    self.journal.write(directory, updated)

                try:
                    result = await self.executor(spec, configuration, directory, record, checkpoint)
                    result = TrialMetrics.model_validate_json(result.model_dump_json())
                    # Executor checkpoints advance identity/stage. Finish from
                    # that durable record, not the pre-execution local snapshot.
                    _, _, record = self.journal.read_or_create(name, configuration, repetition, self.execution)
                    if (result.execution != self.execution or result.canonical_task_ids != spec.canonical_task_ids
                        or result.canonical_count != len(spec.plan.tasks)
                        or (record.executor_sha256 is not None and record.executor_sha256 != result.executor_sha256)
                        or (record.settings_sha256 is not None and record.settings_sha256 != result.settings_sha256)):
                        raise PrerequisiteBlocked('benchmark_result_identity_mismatch')
                    record = record.model_copy(update={'status': 'complete', 'stage': 'reported',
                        'project_id': result.project_id, 'result': result})
                except PrerequisiteBlocked as exc:
                    # Preserve the most recent durable execution checkpoint.
                    _, _, record = self.journal.read_or_create(name, configuration, repetition, self.execution)
                    record = record.model_copy(update={'status': 'blocked', 'reason': exc.code})
                self.journal.write(directory, record)
                records.append(record)
                print(json.dumps({'benchmark': name, 'configuration': configuration.key, 'repetition': repetition,
                    'status': record.status, 'reason': record.reason,
                    'acceptance_success': record.result.acceptance_success if record.result else None}), flush=True)
                if record.status == 'blocked' and record.reason == 'native_prerequisite_failed':
                    # One unusable native backend blocks every subsequent trial.
                    # Preserve this checkpoint; don't spend tokens or boot 71 more guests.
                    break
        return tuple(records)

    def summary(self, selections):
        selections = tuple(selections)
        results, missing, blocked = [], [], []
        for name, configuration, repetition in selections:
            record = self.journal.read_existing(name, configuration, repetition, self.execution)
            identity = f'{name}/{configuration.key}/r{repetition:03d}'
            if record is None:
                missing.append(identity)
            elif record.status == 'complete' and record.result:
                results.append({'trial': identity, 'metrics': record.result.model_dump(mode='json')})
            elif record.status == 'blocked':
                blocked.append({'trial': identity, 'reason': record.reason})
            else:
                missing.append(identity)
        comparison_complete = (self.execution == 'live' and
                {f'{name}/{config.key}/{rep}' for name, config, rep in matrix()}.issubset(
                    {f'{name}/{config.key}/{rep}' for name, config, rep in selections})
                and bool(results) and not missing and not blocked
                and len({item['metrics']['executor_sha256'] for item in results}) == 1
                and results[0]['metrics']['executor_sha256'] is not None
                and len({item['metrics']['settings_sha256'] for item in results}) == 1
                and results[0]['metrics']['settings_sha256'] is not None
                and all(not (set(item['metrics']['unavailable_measurements']) - {'cancellation_success', 'recovery_success'})
                    and all(item['metrics'][field] is not None for field in REQUIRED_MEASUREMENTS)
                    for item in results))
        operations = operational_qualification(self.operations_evidence,
            executor_sha256=results[0]['metrics']['executor_sha256'] if results else None,
            settings_sha256=results[0]['metrics']['settings_sha256'] if results else None,
            execution_backend=getattr(getattr(getattr(self.executor, 'settings', None),
                'sandbox', None), 'backend', 'windows_sandbox'))
        groups = {}
        for item in results:
            name, configuration, _ = item['trial'].split('/')
            groups.setdefault((name, configuration), []).append(item['metrics']['acceptance_success'])
        # Comparison failures are measured outcomes. Release still requires a
        # reproducibly successful configuration for each representative project.
        successful_projects = sorted({name for (name, _), outcomes in groups.items()
                                      if len(outcomes) >= 3 and all(outcomes)})
        representative_success = successful_projects == ['expense_cli', 'job_service', 'url_shortener']
        blockers = []
        if not comparison_complete:
            blockers.append('comparison_incomplete_or_unmeasured')
        if not representative_success:
            blockers.append('representative_success_not_reproduced')
        if not operations['passed']:
            blockers.append(operations['reason'])
        return {'schema_version': 2, 'execution': self.execution, 'completed': len(results),
            'expected': len(selections), 'blocked': blocked, 'pending': missing, 'results': results,
            'comparison_complete': comparison_complete,
            'successful_trials': sum(item['metrics']['acceptance_success'] for item in results),
            'reproducibly_successful_projects': successful_projects,
            'operational_qualification': operations, 'release_blockers': blockers,
            'release_gate_passed': comparison_complete and representative_success and operations['passed'],
            'recommended_inference_slots': 1, 'slot_recommendation_basis': 'M8 qualified one-slot profile; two slots remain unpromoted'}


REQUIRED_MEASUREMENTS = ('inference_queue_ms', 'sandbox_cold_start_ms', 'malformed_output_rate',
    'truncated_output_rate', 'peak_vram_mib', 'peak_ram_bytes', 'peak_cpu_percent',
    'local_output_tokens_per_second', 'verification_command_ms')


_REPORT_VERIFICATION_TIMING = object()


def metrics_from_report(report: ProjectReport, spec: BenchmarkProject, *, context_compactions: int,
                        report_hash: str, report_path: str, measurements: EventMeasurements | None = None,
                        verification_command_ms=_REPORT_VERIFICATION_TIMING) -> TrialMetrics:
    durations = [command.duration_ms for item in report.verification_results for command in item.commands]
    measured = (measurements or EventMeasurements()).model_dump(exclude={'schema_version'})
    measured['local_output_tokens_per_second'] = (
        report.local_usage.output_tokens * 1000 / report.local_usage.latency_ms_total
        if report.local_usage.output_tokens is not None and report.local_usage.latency_ms_total
        else None)
    if verification_command_ms is _REPORT_VERIFICATION_TIMING:
        verification_command_ms = (sum(durations)
            if durations and all(value is not None for value in durations)
            and not report.omitted_details.get('verification_results', 0) else None)
    if verification_command_ms is not None and (
        type(verification_command_ms) is not int or not 0 <= verification_command_ms <= 2**63 - 1
    ):
        raise ValueError('verification duration is outside policy')
    measured['verification_command_ms'] = verification_command_ms
    unknown = tuple(field for field in REQUIRED_MEASUREMENTS if measured.get(field) is None)
    return TrialMetrics(execution='live', acceptance_success=report.project_status is ProjectStatus.SUCCEEDED,
        project_id=report.project_id, canonical_task_ids=spec.canonical_task_ids, canonical_count=len(spec.plan.tasks),
        locally_completed=report.autonomy.canonical_completed_locally,
        frontier_assisted=report.autonomy.canonical_frontier_assisted, human_rescued=report.autonomy.canonical_human_rescued,
        attempts=report.attempts.total, attempts_per_task=report.attempts.total / len(spec.plan.tasks),
        wall_clock_seconds=report.project_wall_clock_seconds, local_input_tokens=report.local_usage.input_tokens,
        local_output_tokens=report.local_usage.output_tokens, local_latency_ms=report.local_usage.latency_ms_total,
        supervisor_calls=report.supervisor_usage.recorded_calls,
        supervisor_input_tokens=report.supervisor_usage.input_tokens, supervisor_cached_tokens=report.supervisor_usage.cached_tokens,
        supervisor_cache_write_tokens=report.supervisor_usage.cache_write_tokens, supervisor_output_tokens=report.supervisor_usage.output_tokens,
        cost_microusd=report.supervisor_usage.settled_cost_microusd,
        **measured,
        context_compactions=context_compactions, verification_failures=sum(value for key, value in
            report.verification.by_state.items() if key in {'fail', 'timeout', 'environment_error', 'interrupted'}),
        integration_failures=report.integrations.by_state.get('rejected', 0),
        report_sha256=report_hash, report_path=report_path, unavailable_measurements=unknown)


class LiveExecutor:
    """This process is a conductor owner; models never execute on the host."""

    def __init__(self, *, assets_root: Path, settings: Settings | None = None,
                 allow_supervisor=False, timeout_seconds=7200, enable_fastapi_runtime=False):
        self.assets = assets_root.resolve()
        self.settings = settings or Settings()
        self.allow_supervisor = allow_supervisor
        if type(timeout_seconds) is not int or not 1 <= timeout_seconds <= 7200:
            raise ValueError('benchmark_timeout_outside_policy')
        self.timeout_seconds = timeout_seconds
        self.shared = LocalRuntimeFactory(self.assets, enable_fastapi_runtime=enable_fastapi_runtime,
            execution_backend=self.settings.sandbox.backend,settings=self.settings)
        self.executor_sha256 = implementation_hash()
        self.settings_sha256 = hashlib.sha256(json.dumps({
            'settings': self.settings.model_dump(mode='json'),
            'timeout_seconds': self.timeout_seconds,
            'enable_fastapi_runtime': enable_fastapi_runtime,
        }, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()).hexdigest()

    def preflight(self, spec, configuration):
        if configuration.slots != 1:
            raise PrerequisiteBlocked('two_slots_unqualified')
        if configuration.supervisor and not self.allow_supervisor:
            raise PrerequisiteBlocked('supervisor_measurements_not_enabled')
        if self.settings.sandbox.backend == 'linux_docker':
            from localforge.errors import LocalForgeError
            from localforge.linux_executor.contracts import (
                require_benchmark_qualification,
            )
            try:
                self.shared.environment_hash_for(spec.profile)
                require_benchmark_qualification(self.assets / 'build/linux-vm',
                    executor_sha256=self.executor_sha256, settings_sha256=self.settings_sha256)
            except (OSError, ValueError, LocalForgeError) as exc:
                raise PrerequisiteBlocked('linux_benchmark_qualification_pending') from exc
            # Imports are checked by a fresh protected fixture in the pinned
            # image before project seeding or loading a model, on every trial.
            return
        runtime_root, _, _ = self.shared.environment_paths(
            spec.profile, self.shared.environment_hash_for(spec.profile))
        for module in spec.required_imports:
            root = runtime_root / 'python/Lib/site-packages' / module
            # Actual directory layout is recorded by the pinned M6 inventory.
            alternatives = (root, runtime_root / 'Lib/site-packages' / module)
            if not any(path.is_dir() for path in alternatives):
                raise PrerequisiteBlocked('offline_benchmark_environment_missing')

    @staticmethod
    def seed(spec, directory):
        repo = directory / 'repo'
        if repo.exists():
            raise PrerequisiteBlocked('fixture_preparation_incomplete')
        repo.mkdir()
        manager = RepositoryManager(repo, directory / 'seed-git')
        manager.admit(create_repo=True, integration_ref='refs/localforge/benchmark-seed')
        admitted = manager.require_admitted()
        for name, text in spec.initial_files.items():
            destination = repo / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            inspect_directory(destination.parent, trusted_root=repo)
            with destination.open('x', encoding='utf-8', newline='\n') as stream:
                stream.write(text)
        manager.plumbing(admitted, ['add', '--', *sorted(spec.initial_files)], work_tree=repo, index_file=admitted.index_path)
        tree = manager.plumbing(admitted, ['write-tree'], index_file=admitted.index_path).stdout.decode().strip()
        commit = manager.plumbing(admitted, ['commit-tree', tree, '-p', admitted.initial_sha],
            input_bytes=b'LocalForge frozen benchmark contracts\n',
            environment=manager.identity_environment_at(datetime(2026, 9, 1, tzinfo=UTC))).stdout.decode().strip()
        manager.git.run(['update-ref', 'refs/heads/main', commit, admitted.initial_sha], git_dir=admitted.common_dir)

    async def __call__(self, spec, configuration, directory, record, checkpoint):
        if record.stage == 'new' and record.executor_sha256 is None and record.settings_sha256 is None:
            record = record.model_copy(update={'executor_sha256': self.executor_sha256,
                                               'settings_sha256': self.settings_sha256})
            checkpoint(record)
        if record.executor_sha256 != self.executor_sha256 or record.settings_sha256 != self.settings_sha256:
            raise PrerequisiteBlocked('benchmark_executor_or_settings_changed')
        self.preflight(spec, configuration)
        try:
            await verify_native_prerequisite(shared=self.shared, spec=spec, directory=directory,
                executor_sha256=self.executor_sha256, settings_sha256=self.settings_sha256)
        except NativePreflightFailed as exc:
            raise PrerequisiteBlocked('native_prerequisite_failed') from exc
        if record.stage == 'new':
            await asyncio.to_thread(self.seed, spec, directory)
            record = record.model_copy(update={'stage': 'seeded'})
            checkpoint(record)
        settings = self.settings.model_copy(update={'runtime': RuntimeSettings(logical_workers=configuration.workers)})
        ids = iter(spec.canonical_task_ids)
        with StateRootOwner(directory / 'state') as owner:
            database = SQLiteStore(owner.state_root)
            control = ControlService(store=StateStore(database), owner=owner, runtime_factory=self.shared,
                settings=settings, profile=spec.check_profile(), plan_compiler=PlanCompiler(uuid_factory=lambda: next(ids)))
            control.reviewer_enabled = configuration.reviewer
            sampler = None
            try:
                init = ControlRequest(operation_id=record.operation_id, command='init', arguments={
                    'repository': str(directory / 'repo'), 'objective': spec.objective,
                    'profile': spec.profile, 'create_repo': False, 'enable_supervisor': configuration.supervisor})
                if record.stage == 'seeded':
                    response = await control.handle(init)
                    if response.status == 'failed':
                        raise PrerequisiteBlocked(response.error_type)
                    record = record.model_copy(update={'stage': 'initialized', 'project_id': response.project_id})
                    checkpoint(record)
                project_id = record.project_id
                project = control.store.get_project(project_id)
                if project is None or project.policy_snapshot.get('python_policy_hash') != control.profile.policy_hash:
                    raise PrerequisiteBlocked('benchmark_project_identity_mismatch')

                def sample_sink(payload):
                    current = control.store.get_project(project_id)
                    EventAppender(database).append(EventDraft(event_id=uuid4(), project_id=project_id,
                        entity_type='project', entity_id=project_id, entity_version=current.version,
                        event_type='benchmark_host_sample', occurred_at=datetime.now(UTC), payload=payload, redacted=True))

                candidate_sampler = ResourceSampler(sample_sink)
                await candidate_sampler.__aenter__()
                sampler = candidate_sampler
                if record.stage == 'initialized':
                    if project.status is ProjectStatus.DRAFT:
                        response = await control.handle(ControlRequest(operation_id=operation_for(record.operation_id, 'plan'),
                            command='plan', project_id=project_id, expected_version=project.version,
                            arguments={'plan': spec.plan.model_dump(mode='json')}))
                        if response.status == 'failed':
                            raise PrerequisiteBlocked(response.error_type)
                    record = record.model_copy(update={'stage': 'planned'})
                    checkpoint(record)
                plan = control.store.get_project_plan(project_id)
                if tuple(UUID(value) for value in plan.get('canonical_task_ids', ())) != spec.canonical_task_ids:
                    raise PrerequisiteBlocked('benchmark_canonical_identity_mismatch')
                project = control.store.get_project(project_id)
                if project.status not in {ProjectStatus.SUCCEEDED, ProjectStatus.FAILED, ProjectStatus.CANCELLED}:
                    response = await control.handle(ControlRequest(operation_id=uuid4(), command='resume',
                        project_id=project_id, expected_version=project.version))
                    if response.status == 'failed':
                        raise PrerequisiteBlocked(response.error_type)
                    record = record.model_copy(update={'stage': 'running'})
                    checkpoint(record)
                    job = control._jobs[project_id]
                    try:
                        await asyncio.wait_for(asyncio.shield(job), timeout=self.timeout_seconds)
                    except TimeoutError:
                        # Capture running project IDs before the job removes its
                        # conductor; close drains it and persists PAUSED.
                        await control.close()
                        raise PrerequisiteBlocked('benchmark_timeout')
                    operation = await control.handle(ControlRequest(operation_id=uuid4(), command='inspect',
                        project_id=project_id, arguments={'operation_id': str(response.operation_id)}))
                    outcome = operation.result.get('response', {})
                    if outcome.get('status') == 'failed':
                        raise PrerequisiteBlocked(outcome.get('error_type', 'benchmark_execution_failed'))
                closing_sampler = sampler
                sampler = None
                await closing_sampler.__aexit__(None, None, None)
                if implementation_hash() != self.executor_sha256:
                    raise PrerequisiteBlocked('benchmark_implementation_changed_during_trial')
                report = control.reports.persist_report(project_id)
                compactions = database.fetch_one("SELECT COUNT(*) FROM events WHERE project_id=? AND event_type='local_history_compacted'",
                                                 (str(project_id),))[0]
                metrics = metrics_from_report(report.report, spec, context_compactions=compactions,
                    report_hash=report.sha256, report_path=report.relative_path,
                    measurements=collect_event_measurements(database, project_id),
                    verification_command_ms=collect_verification_duration(database, project_id))
                return metrics.model_copy(update={'executor_sha256': self.executor_sha256,
                                                   'settings_sha256': self.settings_sha256})
            finally:
                try:
                    await control.close()
                finally:
                    try:
                        if sampler is not None:
                            await sampler.__aexit__(None, None, None)
                    finally:
                        database.close()

    async def close(self):
        await self.shared.close()


def operation_for(operation: UUID, suffix: str) -> UUID:
    from localforge.context.bundle import deterministic_uuid4
    return deterministic_uuid4((str(operation) + '/' + suffix).encode())


def implementation_hash(root: Path | None = None) -> str:
    root = (root or Path(__file__).resolve().parents[1]).resolve()
    files = []
    for path in sorted(root.rglob('*.py')):
        data, _, digest = read_verified_regular_file(path, trusted_root=root, max_bytes=2 * 1024 * 1024)
        files.append({'path': path.relative_to(root).as_posix(), 'bytes': len(data), 'sha256': digest})
    if not files:
        raise ValueError('benchmark_implementation_missing')
    return hashlib.sha256(json.dumps(files, sort_keys=True, separators=(',', ':'),
        ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--assets-root', type=Path, required=True)
    parser.add_argument('--config', type=Path)
    parser.add_argument('--project', choices=('expense_cli', 'url_shortener', 'job_service'))
    parser.add_argument('--workers', type=int, choices=(1, 2))
    parser.add_argument('--reviewer', choices=('enabled', 'disabled'))
    parser.add_argument('--supervisor', choices=('enabled', 'disabled'), default='disabled')
    parser.add_argument('--allow-supervisor-measurements', action='store_true')
    parser.add_argument('--enable-qualified-fastapi-runtime', action='store_true',
                        help='Select the qualified offline FastAPI image for new API benchmark projects')
    parser.add_argument('--max-trials', type=int)
    parser.add_argument('--timeout-seconds', type=int, default=7200,
                        help='Per-trial execution deadline, then safe drain (1..7200; diagnostics may use less)')
    parser.add_argument('--summary-only', action='store_true')
    parser.add_argument('--operations-evidence', type=Path,
                        help='Source/settings-bound output from scripts/qualify_m11_operations.py')
    args = parser.parse_args(argv)
    if args.max_trials is not None and args.max_trials < 1:
        parser.error('max-trials must be positive')
    if not 1 <= args.timeout_seconds <= 7200:
        parser.error('timeout-seconds must be between 1 and 7200')
    selections = tuple(item for item in matrix() if
        (args.project is None or item[0] == args.project) and
        (args.workers is None or item[1].workers == args.workers) and
        (args.reviewer is None or item[1].reviewer == (args.reviewer == 'enabled')) and
        item[1].supervisor == (args.supervisor == 'enabled'))
    executor = LiveExecutor(assets_root=args.assets_root,
        settings=Settings.from_toml(args.config) if args.config else None,
        allow_supervisor=args.allow_supervisor_measurements, timeout_seconds=args.timeout_seconds,
        enable_fastapi_runtime=args.enable_qualified_fastapi_runtime)
    harness = BenchmarkHarness(root=args.root, executor=executor, execution='live',
        operations_evidence=args.operations_evidence)

    async def execute():
        try:
            if not args.summary_only:
                await harness.run(selections, max_trials=args.max_trials)
            summary = harness.summary(matrix())
            path = args.root / 'summary.json'
            path.write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
            print(json.dumps({key: value for key, value in summary.items() if key != 'results'}), flush=True)
            return 0 if summary['release_gate_passed'] else 1
        finally:
            await executor.close()

    return asyncio.run(execute())


if __name__ == '__main__':
    raise SystemExit(main())
