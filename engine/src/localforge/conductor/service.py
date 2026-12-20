"""M7 conductor: one owner of claims, worker results, and Git publication."""

from __future__ import annotations

import asyncio
import hashlib
import shutil
import time
from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any
from uuid import UUID, uuid4

from localforge.agents import Reviewer, WorkerSession
from localforge.conductor.feedback import (
    IntegrationCheckFailed,
    compact_check,
    compact_repair_items,
    previous_attempt_items,
    save_failure_feedback,
    with_reviewer_feedback,
    worker_check_feedback,
)
from localforge.conductor.inspection import required_import_creates
from localforge.conductor.operations import AttemptCoordinator, CompletionDisposition
from localforge.conductor.recovery_records import record_path, write_record
from localforge.conductor.reducer import AttemptCompletion
from localforge.conductor.repair_inputs import (
    RepairInput,
    seed_workspace,
    validate_repair_record,
    validate_source_scope,
)
from localforge.context.budget import ContextBudget
from localforge.context.provider import ContextProvider
from localforge.domain.attempt import Attempt, AttemptKind, AttemptStatus, FailureClass
from localforge.domain.execution import ReviewVerdict, VerificationStatus
from localforge.domain.project import ProjectStatus
from localforge.domain.task import Task, TaskStatus
from localforge.errors import (
    ActionValidationError,
    ContextBudgetError,
    InferenceCancelledError,
    InferenceError,
    IntegrationVerificationError,
    SandboxError,
    ToolError,
    VerificationError,
    WorkerLimitError,
)
from localforge.models import CancellationToken
from localforge.persistence.store import StateStore
from localforge.profiles import PythonProfile
from localforge.repository.exchange import (
    CandidateCommit,
    SnapshotEntry,
    SnapshotManifest,
    build_exchange_manifest,
    build_snapshot_manifest,
)
from localforge.repository.integration import (
    IntegrationState,
    IntegrationStore,
    TrialVerifier,
)
from localforge.repository.manager import RepositoryManager
from localforge.scheduler import ClaimInput, Scheduler
from localforge.security import path_is_within_scope
from localforge.tools import ToolExecutor
from localforge.tools.workspace import scan_workspace
from localforge.verification.engine import Verifier


@dataclass(frozen=True, slots=True)
class PreparedAttempt:
    ticket: ClaimInput
    source: SnapshotManifest
    worker_root: Path


@dataclass(frozen=True, slots=True)
class ConductorReport:
    project_id: UUID
    task_id: UUID
    attempt_id: UUID
    candidate_sha: str
    integrated_sha: str
    command_ids: tuple[str, ...]
    verification_run_id: UUID
    integration_id: UUID
    changed_paths: tuple[str, ...] = ()


class Conductor:
    """Sequential M7 reducer loop; model and Sandbox work remain outside SQLite.

    The caller supplies a provider factory and trial verifier. M8 and M9 may
    replace those without giving either provider ownership of state or Git.
    """

    def __init__(
        self, *, store: StateStore, manager: RepositoryManager,
        verifier: Verifier, profile: PythonProfile,
        provider_factory: Callable[[Task, Attempt], object],
        trial_verifier: TrialVerifier,
        tool_executor: ToolExecutor,
        state_root: Path,
        reviewer_factory: Callable[[Task, Attempt], object] | None = None,
        session_id: UUID | None = None,
        logical_workers: int = 2,
        context_input_limit: int = 100_000,
        max_output_tokens: int = 1024,
        model_temperature: float = 0.0,
        audit_sink: Callable | None = None,
        timing_sink: Callable | None = None,
        context_token_counter: Callable | None = None,
        review_token_counter: Callable | None = None,
        allow_guided_repairs: bool = False,
    ) -> None:
        self.store = store
        self.manager = manager
        self.verifier = verifier
        self.profile = profile
        self.provider_factory = provider_factory
        self.reviewer_factory = reviewer_factory
        self.trial_verifier = trial_verifier
        self.tool_executor = tool_executor
        self.state_root = Path(state_root).resolve()
        self.session_id = session_id or uuid4()
        self.logical_workers = logical_workers
        self.context_input_limit = context_input_limit
        self.max_output_tokens = max_output_tokens
        from localforge.models.protocol import sampling_temperature
        self.model_temperature = sampling_temperature(model_temperature)
        self.audit_sink = audit_sink
        self.timing_sink = timing_sink
        self.context_token_counter = context_token_counter
        self.review_token_counter = review_token_counter
        self.allow_guided_repairs = allow_guided_repairs
        self.coordinator = AttemptCoordinator(store, conductor_session_id=self.session_id)
        self._cancel = CancellationToken()
        self._worker_slots = asyncio.Semaphore(logical_workers)
        self._decoding_slot = asyncio.Semaphore(1)
        self._sandbox_slot = asyncio.Semaphore(1)
        self._integration_slot = asyncio.Semaphore(1)
        self._reducer_queue: asyncio.Queue[tuple[Callable[[], Any], asyncio.Future[Any]]] | None = None
        self._reducer_task: asyncio.Task[None] | None = None

    @asynccontextmanager
    async def _decode(self, task, attempt):
        started = time.perf_counter_ns()
        async with self._decoding_slot:
            if self.timing_sink:
                self.timing_sink('inference_queue_ms', (time.perf_counter_ns() - started) // 1_000_000,
                                 task=task, attempt=attempt)
            yield

    async def _reduce(self, operation: Callable[[], Any]) -> Any:
        """Serialize conductor-owned state transitions on one asyncio queue."""

        if self._reducer_task is None or self._reducer_task.done():
            self._reducer_queue = asyncio.Queue()
            self._reducer_task = asyncio.create_task(self._reducer_loop())
        future = asyncio.get_running_loop().create_future()
        assert self._reducer_queue is not None
        await self._reducer_queue.put((operation, future))
        return await future

    async def _reducer_loop(self) -> None:
        assert self._reducer_queue is not None
        # Transitions are synchronous on the owner loop. Drain this batch and
        # release the task instead of keeping an idle queue waiter alive after
        # its owning job is dropped. A later _reduce starts a fresh batch.
        # There is no await between observing an empty queue and returning.
        while not self._reducer_queue.empty():
            operation, future = self._reducer_queue.get_nowait()
            if future.cancelled():
                continue
            try:
                future.set_result(operation())
            except Exception as exc:  # noqa: BLE001 - propagate arbitrary reducer failures
                future.set_exception(exc)

    def prepare(self, task: Task) -> PreparedAttempt:
        """Create the immutable ticket before opening the claim transaction."""

        project = self.store.get_project(task.project_id)
        if project is None or project.status not in {ProjectStatus.READY, ProjectStatus.RUNNING}:
            raise ValueError("project is not runnable")
        current_task = self.store.get_task(task.id)
        if current_task != task or task.status is not TaskStatus.PENDING:
            raise ValueError("task changed before preparation or is not pending")
        history = tuple(StateStore._attempt_from_row(row) for row in self.store.database.fetch_all(
            'SELECT * FROM attempts WHERE task_id=? ORDER BY ordinal', (str(task.id),)))
        previous = history[-1] if history else None
        base_sha = history[0].base_sha if history else project.integration_tip
        attempt_id, operation_id = uuid4(), uuid4()
        workspace = self.manager.create_attempt_workspace(
            operation_id=operation_id, project_id=task.project_id,
            task_id=task.id, attempt_id=attempt_id, base_sha=base_sha,
        )
        seed = None
        if previous and previous.status in {AttemptStatus.FAILED, AttemptStatus.PASSED,
                                           AttemptStatus.INTERRUPTED, AttemptStatus.CANCELLED}:
            seed = seed_workspace(self.manager, self.store, self.state_root, task, previous, workspace)
        source = self.manager.export_snapshot(workspace)
        validate_source_scope(self.manager, source, task)
        if seed is not None:
            if source.entries != seed.entries:
                raise ValueError('prepared repair differs from its immutable checkpoint')
            write_record(record_path(self.state_root, 'repair_input', attempt_id), 'repair_input',
                RepairInput(attempt_id=attempt_id, source_manifest_hash=source.manifest_hash,
                    previous_attempt_id=previous.id, previous_session_id=previous.session_id,
                    previous_version=previous.version, checkpoint_manifest_hash=seed.manifest_hash),
                state_root=self.state_root)
        worker_root = self.state_root / "worker-inputs" / attempt_id.hex
        if worker_root.exists():
            raise FileExistsError(worker_root)
        shutil.copytree(source.root_path, worker_root, ignore=shutil.ignore_patterns(".git"))
        ticket = ClaimInput(
            source.manifest_hash, Path(workspace.path), attempt_id,
            operation_id, source.source_revision,
            expected_integration_tip=project.integration_tip, expected_task_version=task.version,
            expected_previous_attempt_id=previous.id if previous else None,
            expected_previous_version=previous.version if previous else None,
        )
        return PreparedAttempt(ticket, source, worker_root)

    async def run_one(self, project_id: UUID, prepared: PreparedAttempt) -> ConductorReport | None:
        """Claim, execute, verify, publish and report one prepared task."""

        if self._cancel.cancelled:
            return None
        async with self._worker_slots:
            scheduler = Scheduler(
                self.store, session_id=self.session_id,
                claim_inputs={prepared.source.task_id: prepared.ticket},
                logical_workers=self.logical_workers,
                allow_guided_repairs=self.allow_guided_repairs,
            )
            claims = await self._reduce(lambda: scheduler.claim_ready(project_id, 1))
            if not claims:
                return None
            attempt = claims[0]
            if attempt.id != prepared.source.attempt_id or attempt.input_manifest_hash != prepared.source.manifest_hash:
                raise ValueError("claim does not bind the prepared source")
            task = self.store.get_task(attempt.task_id)
            assert task is not None
            validate_repair_record(self.manager, self.store, self.state_root, task, attempt, prepared.source)
            await self._reduce(lambda: self.coordinator.advance(attempt.id, AttemptStatus.RUNNING))
            previous_items = previous_attempt_items(self.state_root, self.store, task, attempt)
            from localforge.conductor.guidance import context_items
            previous_items = context_items(self.store,task,attempt,previous_items)
            try:
                context = await self._repair_context(prepared, task, attempt, previous_items)
            except InferenceCancelledError:
                await self._reduce(lambda: self.coordinator.stop(
                    attempt.id, cancelled=self._project_cancelled(project_id)))
                return None
            except ContextBudgetError:
                await self._reduce(lambda: self.coordinator.advance(attempt.id, AttemptStatus.VERIFYING))
                await self._reduce(lambda: self._fail(attempt, task, FailureClass.IMPLEMENTATION,
                    'required repair context exceeds the context budget'))
                return None
            tool_session = self.tool_executor.open_session(
                operation_id=prepared.ticket.operation_id,
                session_id=self.session_id, attempt_id=attempt.id,
                source_revision=attempt.base_sha,
                workspace_root=prepared.worker_root,
                baseline_manifest=prepared.source,
                write_scope=task.write_scope,
                allowed_check_ids=self._worker_check_ids(task),
                check_manifest=self.profile,
            )
            if attempt.kind is AttemptKind.REVIEW_REPAIR:
                if self.reviewer_factory is None:
                    await self._reduce(lambda: self.coordinator.advance(
                        attempt.id, AttemptStatus.VERIFYING,
                    ))
                    await self._reduce(lambda: self._fail(
                        attempt, task, FailureClass.UNKNOWN, "local reviewer unavailable",
                    ))
                    return None
                reviewer_provider = self.reviewer_factory(task, attempt)
                reviewer = Reviewer(
                    provider=reviewer_provider, tool_session=tool_session,
                    context=context, provider_name=reviewer_provider.provider,
                    model=reviewer_provider.model, max_input_tokens=100_000,
                    max_output_tokens=self.max_output_tokens,
                    temperature=self.model_temperature,
                )
                previous = (
                    self.store.get_attempt(attempt.previous_attempt_id)
                    if attempt.previous_attempt_id else None
                )
                summary = (
                    f"Previous local repair failed: {previous.failure_class.value}; "
                    f"fingerprint {previous.failure_fingerprint}. Suggest one bounded repair."
                    if previous and previous.failure_class and previous.failure_fingerprint
                    else "Review the previous failed attempt and guide one bounded repair."
                )
                try:
                    async with self._decode(task, attempt):
                        review = await reviewer.review(
                            worker_summary=summary,
                            verification=None, cancel=self._cancel,
                        )
                    self._cancel.raise_if_cancelled()
                except InferenceCancelledError:
                    await self._reduce(lambda: self.coordinator.stop(
                        attempt.id, cancelled=self._project_cancelled(project_id),
                    ))
                    return None
                except InferenceError as exc:
                    detail = type(exc).__name__
                    await self._reduce(lambda: self.coordinator.advance(
                        attempt.id, AttemptStatus.VERIFYING,
                    ))
                    await self._reduce(lambda: self._fail(
                        attempt, task, FailureClass.UNKNOWN, detail,
                    ))
                    return None
                finally:
                    if self.audit_sink:
                        self.audit_sink('reviewer', (reviewer.audit_record,) if reviewer.audit_record else (),
                                        task=task, attempt=attempt)
                if review.review.verdict is not ReviewVerdict.REPAIR:
                    await self._reduce(lambda: self.coordinator.advance(
                        attempt.id, AttemptStatus.VERIFYING,
                    ))
                    await self._reduce(lambda: self._fail(
                        attempt, task, FailureClass.UNKNOWN,
                        f"local review verdict:{review.review.verdict.value}",
                    ))
                    return None
                previous_items = with_reviewer_feedback(previous_items, review.review,
                    source_revision=prepared.source.source_revision, write_scope=tool_session.write_scope)
                try:
                    context = await self._repair_context(prepared, task, attempt, previous_items, for_review=False)
                except InferenceCancelledError:
                    await self._reduce(lambda: self.coordinator.stop(
                        attempt.id, cancelled=self._project_cancelled(project_id)))
                    return None
                except ContextBudgetError:
                    await self._reduce(lambda: self.coordinator.advance(attempt.id, AttemptStatus.VERIFYING))
                    await self._reduce(lambda: self._fail(attempt, task, FailureClass.IMPLEMENTATION,
                        'required reviewer repair context exceeds the context budget'))
                    return None
            provider = self.provider_factory(task, attempt)
            inherited_paths = (tuple(validate_source_scope(self.manager, prepared.source, task))
                               if attempt.previous_attempt_id else ())
            inspection_paths = self._required_read_paths(task, prepared.source, inherited_paths=inherited_paths)
            worker = WorkerSession(
                provider=provider, broker=self.tool_executor,
                tool_session=tool_session, context=context,
                provider_name=provider.provider, model=provider.model,
                max_input_tokens=100_000, max_turns=32,
                max_output_tokens=self.max_output_tokens,
                temperature=self.model_temperature,
                required_tool_names=("apply_patch", "run_check"),
                required_check_ids=task.validation_policy.required_command_ids,
                finish_check_ids=self._worker_check_ids(task),
                required_read_paths=inspection_paths,
                required_import_creates=required_import_creates(
                    prepared.source, inspection_paths, task.write_scope,
                ),
            )
            try:
                async with self._decode(task, attempt):
                    result = await worker.run(cancel=self._cancel)
                self._cancel.raise_if_cancelled()
            except InferenceCancelledError:
                await self._reduce(lambda: self.coordinator.stop(
                    attempt.id, cancelled=self._project_cancelled(project_id),
                ))
                return None
            except SandboxError as exc:
                detail = type(exc).__name__
                await self._reduce(lambda: self.coordinator.advance(
                    attempt.id, AttemptStatus.VERIFYING,
                ))
                await self._reduce(lambda: self._fail(
                    attempt, task, FailureClass.ENVIRONMENT, detail,
                ))
                return None
            except (InferenceError, ToolError) as exc:
                detail = type(exc).__name__
                if isinstance(exc, WorkerLimitError) and exc.reason is not None:
                    detail += ':' + exc.reason
                await self._reduce(lambda: self.coordinator.advance(
                    attempt.id, AttemptStatus.VERIFYING,
                ))
                failure_class = (
                    FailureClass.PROTOCOL if isinstance(exc, ActionValidationError)
                    else FailureClass.IMPLEMENTATION
                )
                await self._reduce(lambda: self._fail(
                    attempt, task, failure_class, detail,
                    check_feedback=worker_check_feedback(worker.audit_records),
                    prepared=prepared if failure_class is FailureClass.IMPLEMENTATION else None,
                ))
                return None
            finally:
                if self.audit_sink:
                    self.audit_sink('worker', worker.audit_records, task=task, attempt=attempt)
            await self._reduce(lambda: self.coordinator.advance(
                attempt.id, AttemptStatus.VERIFYING,
            ))
            frozen = self._freeze(prepared)
            try:
                async with self._sandbox_slot:
                    verification = await self.verifier.verify(
                        snapshot=frozen, session_id=self.session_id,
                        policy=self.profile,
                        command_ids=task.validation_policy.required_command_ids,
                        cancel=self._cancel,
                    )
                self._cancel.raise_if_cancelled()
            except InferenceCancelledError:
                await self._reduce(lambda: self.coordinator.stop(
                    attempt.id, cancelled=self._project_cancelled(project_id),
                ))
                return None
            except (SandboxError, VerificationError) as exc:
                detail = type(exc).__name__
                if self._cancel.cancelled:
                    await self._reduce(lambda: self.coordinator.stop(
                        attempt.id, cancelled=self._project_cancelled(project_id),
                    ))
                    return None
                await self._reduce(lambda: self._fail(
                    attempt, task, FailureClass.ENVIRONMENT, detail,
                ))
                return None
            completion = AttemptCompletion(
                self.session_id, attempt.id, task.version, AttemptStatus.PASSED,
            )
            if verification.status is not VerificationStatus.PASS:
                if verification.status is VerificationStatus.INTERRUPTED and self._cancel.cancelled:
                    await self._reduce(lambda: self.coordinator.stop(
                        attempt.id, cancelled=self._project_cancelled(project_id),
                    ))
                    return None
                failure_class = {
                    VerificationStatus.ENVIRONMENT_ERROR: FailureClass.ENVIRONMENT,
                    VerificationStatus.TIMEOUT: FailureClass.TIMEOUT,
                    VerificationStatus.INTERRUPTED: FailureClass.ENVIRONMENT,
                    VerificationStatus.FAIL: FailureClass.VERIFICATION,
                }[verification.status]
                await self._reduce(lambda: self._fail(
                    attempt, task, failure_class,
                    f"verification:{verification.status.value}:{verification.run_id}",
                    check_feedback=self._verification_feedback(verification, frozen),
                ))
                return None
            if set(result.completion.changed_paths) != self._changed_paths(prepared.source, frozen):
                await self._reduce(lambda: self._fail(
                    attempt, task, FailureClass.PROTOCOL,
                    "worker changed-path declaration differs from frozen source",
                ))
                return None
            candidate = self._candidate(prepared, frozen, attempt)
            accepted = await self._reduce(lambda: self.coordinator.complete(
                completion, candidate_sha=candidate.commit_sha,
                candidate_ref=candidate.candidate_ref,
            ))
            if accepted.disposition is not CompletionDisposition.ACCEPTED:
                return None
            # Acquire on the owner loop; the trial callback runs in a thread
            # and must share admission with other workers' guest checks.
            async with self._integration_slot, self._sandbox_slot:
                if self._cancel.cancelled:
                    return None
                integration_id, operation_id = uuid4(), uuid4()
                try:
                    integrated = await asyncio.to_thread(
                        self.manager.integrate,
                        candidate, database=self.store.database,
                        verifier=self.trial_verifier,
                        integration_id=integration_id, operation_id=operation_id,
                    )
                except IntegrationVerificationError as exc:
                    # Only a durable rejected intent with an unchanged ref is
                    # repairable. Other failures still stop the project.
                    intent = IntegrationStore(self.store.database).get(integration_id)
                    current_task = self.store.get_task(task.id)
                    current_attempt = self.store.get_attempt(attempt.id)
                    project = self.store.get_project(project_id)
                    if (intent is None or intent.state is not IntegrationState.REJECTED
                        or intent.task_id != task.id or intent.candidate_sha != candidate.commit_sha
                        or current_task is None or current_task.status is not TaskStatus.PENDING
                        or current_attempt is None or current_attempt.status is not AttemptStatus.PASSED
                        or current_attempt.failure_class is not None
                        or current_attempt.candidate_ref != candidate.candidate_ref
                        or current_attempt.session_id != self.session_id
                        or project is None or intent.expected_old_sha != project.integration_tip
                        or self.manager.read_ref(project.integration_ref) != project.integration_tip):
                        raise
                    check_feedback = (exc.check_feedback
                        if isinstance(exc, IntegrationCheckFailed) else None)
                    error_class = type(exc.__cause__).__name__ if exc.__cause__ else type(exc).__name__
                    await self._reduce(lambda: self._record_integration_failure(
                        current_attempt, error_class=error_class,
                        check_feedback=check_feedback,
                    ))
                    return None
            return ConductorReport(
                project_id=project_id, task_id=task.id, attempt_id=attempt.id,
                candidate_sha=candidate.commit_sha,
                integrated_sha=integrated.published_sha,
                command_ids=tuple(command.command_id for command in verification.commands),
                verification_run_id=verification.run_id,
                integration_id=integrated.integration_id,
                changed_paths=tuple(sorted(result.completion.changed_paths)),
            )

    def _worker_check_ids(self, task: Task) -> tuple[str, ...]:
        """Allow fixed profile syntax/lint checks alongside mandatory task checks."""
        return tuple(sorted(set(task.validation_policy.required_command_ids) | {
            check.command_id for check in self.profile.checks if check.category in {'syntax', 'lint'}}))

    def _required_read_paths(
        self, task: Task, source: SnapshotManifest, *, inherited_paths: tuple[str, ...] = (),
    ) -> tuple[str, ...]:
        """Inspect approved pytest inputs and scoped inherited Python changes."""
        existing = {entry.path for entry in source.entries}
        paths = {path for path in inherited_paths if path in existing and path.endswith('.py')
                 and path_is_within_scope(path, task.write_scope)}
        for command_id in task.validation_policy.required_command_ids:
            check = self.profile.get_check(command_id)
            if check.executable != 'python' or check.argv[:2] != ('-m', 'pytest'):
                continue
            for argument in check.argv[2:]:
                if argument.startswith('-'):
                    continue
                path = (PurePosixPath(check.working_directory) / argument.split('::', 1)[0]).as_posix()
                if path.endswith('.py') and path in existing:
                    paths.add(path)
        return tuple(sorted(paths))

    async def _repair_context(self, prepared, task, attempt, previous_items, *, for_review=None):
        if for_review is None:
            for_review = attempt.kind is AttemptKind.REVIEW_REPAIR
        review_source = {entry.path for entry in prepared.source.entries
            if entry.path.endswith('.py') and path_is_within_scope(entry.path, task.write_scope)
            and not entry.path.startswith('tests/')} if for_review else set()
        candidates = (previous_items, *(compact_repair_items(previous_items, cap)
                        for cap in (80, 40, 16))) if previous_items else ((),)
        for items in candidates:
            context = await ContextProvider(prepared.source, previous_attempt_items=items,
                token_counter=getattr(self, 'review_token_counter' if for_review else 'context_token_counter', None)).build(
                task, attempt, ContextBudget(input_limit=self.context_input_limit),
            )
            # Accounting fields are recalculated by the provider. Require every
            # source-bound feedback item; never silently continue without it.
            if (review_source.issubset(item.path for item in context.file_items)
                and len(context.previous_attempt_items) == len(items) and all(
                actual.attempt_id == expected.attempt_id and actual.summary == expected.summary
                and actual.failure_fingerprint == expected.failure_fingerprint
                for actual, expected in zip(context.previous_attempt_items, items, strict=True)
            )):
                return context
        raise ContextBudgetError('required repair feedback or review source was omitted from context')

    def _fail(
        self, attempt: Attempt, task: Task,
        failure_class: FailureClass, detail: str,
        *, check_feedback=None,
        prepared: PreparedAttempt | None = None,
    ) -> None:
        outcome = self.coordinator.complete(
            AttemptCompletion(
                self.session_id, attempt.id, task.version, AttemptStatus.FAILED,
            ),
            failure_class=failure_class, failure_detail=detail,
        )
        if outcome.disposition is CompletionDisposition.ACCEPTED:
            assert outcome.attempt is not None
            # Optional evidence is published only after the completion fence.
            # A crash here leaves settled state with explicitly missing evidence;
            # a stale failure must have neither DB nor filesystem side effects.
            save_failure_feedback(self.state_root, outcome.attempt, failure_class, detail,
                                  check=check_feedback)
            if prepared is not None:
                frozen = self._freeze(prepared)
                validate_source_scope(self.manager, frozen, task)

    def _record_integration_failure(
        self, attempt: Attempt, *, error_class: str, check_feedback=None,
    ) -> None:
        detail = 'integration verification failed: ' + error_class
        updated = Attempt.model_validate({**attempt.model_dump(),
            'failure_class': FailureClass.INTEGRATION,
            'failure_fingerprint': hashlib.sha256(detail.encode()).hexdigest(),
            'version': attempt.version + 1})
        self.store.save_attempt(updated, expected_version=attempt.version,
                                expected_session_id=self.session_id)
        save_failure_feedback(self.state_root, updated, FailureClass.INTEGRATION,
                              detail, check=check_feedback)

    def _verification_feedback(self, result, snapshot):
        from localforge.tools.workspace import source_tree_hash

        command = next((item for item in result.commands if item.status is not VerificationStatus.PASS), None)
        if command is None:
            return None
        stdout, stdout_truncated = self.verifier.output_excerpt(command.stdout)
        stderr, stderr_truncated = self.verifier.output_excerpt(command.stderr)
        return compact_check({'command_id': command.command_id, 'status': command.status.value,
            'exit_code': command.exit_code, 'run_id': str(result.run_id),
            'source_tree_sha': result.source_tree_sha, 'policy_hash': result.policy_hash,
            'environment_image_hash': result.environment_image_hash,
            'stdout_artifact_sha256': command.stdout.sha256 if command.stdout else None,
            'stderr_artifact_sha256': command.stderr.sha256 if command.stderr else None,
            'stdout_excerpt': stdout, 'stderr_excerpt': stderr,
            'stdout_excerpt_truncated': stdout_truncated, 'stderr_excerpt_truncated': stderr_truncated},
            observed_source_hash=source_tree_hash(snapshot.entries))

    def _project_cancelled(self, project_id: UUID) -> bool:
        project = self.store.get_project(project_id)
        return project is not None and project.status is ProjectStatus.CANCELLED

    def _freeze(self, prepared: PreparedAttempt) -> SnapshotManifest:
        root = self.state_root / "exchanges" / prepared.source.attempt_id.hex
        if root.exists():
            raise FileExistsError(root)
        shutil.copytree(prepared.worker_root, root)
        tree = scan_workspace(root, allow_worktree_git_pointer=False)
        entries = tuple(SnapshotEntry(
            path=item.path, sha256=item.sha256,
            byte_length=item.byte_length, mode=item.mode,
        ) for item in tree.files)
        frozen = build_snapshot_manifest(
            operation_id=prepared.ticket.operation_id,
            project_id=prepared.source.project_id,
            task_id=prepared.source.task_id,
            attempt_id=prepared.source.attempt_id,
            source_revision=prepared.source.source_revision,
            root_path=root, entries=entries, created_at=datetime.now(UTC),
        )
        write_record(
            record_path(self.state_root, "frozen", frozen.attempt_id),
            "frozen", frozen, state_root=self.state_root,
        )
        return frozen

    @staticmethod
    def _changed_paths(source: SnapshotManifest, frozen: SnapshotManifest) -> set[str]:
        before = {item.path: item.sha256 for item in source.entries}
        after = {item.path: item.sha256 for item in frozen.entries}
        return {path for path in before.keys() | after.keys() if before.get(path) != after.get(path)}

    def _candidate(
        self, prepared: PreparedAttempt, frozen: SnapshotManifest, attempt: Attempt,
    ) -> CandidateCommit:
        validate_source_scope(self.manager, frozen, self.store.get_task(attempt.task_id))
        exchange = build_exchange_manifest(
            operation_id=prepared.ticket.operation_id,
            source=prepared.source,
            exchange_path=Path(frozen.root_path), entries=frozen.entries,
            created_at=datetime.now(UTC),
        )
        write_record(
            record_path(self.state_root, "exchange", attempt.id),
            "exchange", exchange, state_root=self.state_root,
        )
        imported = self.manager.import_changes(
            exchange, source=prepared.source,
            write_scope=self.store.get_task(attempt.task_id).write_scope,
            allowed_exchange_roots=(self.state_root / "exchanges",),
        )
        candidate = self.manager.create_candidate(
            imported, operation_id=prepared.ticket.operation_id,
            task_base_sha=attempt.base_sha,
        )
        write_record(
            record_path(self.state_root, "candidate", attempt.id),
            "candidate", candidate, state_root=self.state_root,
        )
        return candidate

    def pause(self, project_id: UUID, *, expected_project_version: int | None = None) -> None:
        self._transition_project(project_id, ProjectStatus.PAUSING, expected_version=expected_project_version)
        self._cancel.cancel("project pausing")

    def finish_pause(self, project_id: UUID) -> None:
        self._transition_project(project_id, ProjectStatus.PAUSED)

    def cancel(self, project_id: UUID, *, expected_project_version: int | None = None) -> None:
        self._transition_project(project_id, ProjectStatus.CANCELLED, expected_version=expected_project_version)
        self._cancel.cancel("project cancelled")

    def _transition_project(self, project_id: UUID, target: ProjectStatus, *, expected_version: int | None = None) -> None:
        from localforge.domain.project import validate_project_transition

        project = self.store.get_project(project_id)
        if project is None:
            raise ValueError("project does not exist")
        if expected_version is not None and project.version != expected_version:
            from localforge.errors import ConcurrentUpdateError
            raise ConcurrentUpdateError('project version changed before control transition')
        validate_project_transition(project.status, target)
        updated = project.model_copy(update={
            "status": target, "version": project.version + 1,
            "updated_at": max(datetime.now(UTC), project.updated_at),
        })
        self.store.save_project(updated, expected_version=project.version)
