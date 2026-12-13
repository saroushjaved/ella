"""Owner-fenced recovery using durable provenance, never guessed success."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from pydantic import UUID4

from localforge.conductor.owner_lock import StateRootOwner
from localforge.conductor.recovery_records import (
    MAX_RECORD_BYTES,
    SandboxOwnershipRecord,
    read_record,
    record_path,
)
from localforge.conductor.repair_inputs import (
    validate_repair_record,
    validate_source_scope,
)
from localforge.domain._base import SchemaModel
from localforge.domain.attempt import Attempt, AttemptStatus
from localforge.domain.events import BillingState
from localforge.domain.task import Task, TaskStatus
from localforge.errors import (
    LocalForgeError,
    RepositoryAdmissionError,
    RepositoryDivergedError,
)
from localforge.observability.events import EventAppender, EventDraft
from localforge.persistence.store import BillingUpdate, StateStore
from localforge.repository.exchange import (
    CandidateCommit,
    ExchangeManifest,
    SnapshotManifest,
)
from localforge.repository.integration import (
    IntegrationPublisher,
    IntegrationRecord,
    IntegrationState,
    IntegrationStore,
    TrialVerifier,
)
from localforge.repository.manager import RepositoryManager
from localforge.repository.worktrees import _WorkspaceMarker
from localforge.sandbox.protocol import SandboxRequest
from localforge.sandbox.staging import PreparedSandboxRun, git_tree_sha
from localforge.sandbox.windows import WindowsSandbox
from localforge.security import inspect_directory, read_verified_regular_file
from localforge.tools.workspace import scan_workspace


class RecoveryFenceError(LocalForgeError):
    """Safe public code/detail; no raw process output is returned to the CLI."""

    def __init__(self, code: str, detail: str) -> None:
        self.code = code
        self.detail = detail
        super().__init__(detail)


class RecoveryResult(SchemaModel):
    project_id: UUID4
    interrupted_attempt_ids: tuple[UUID4, ...] = ()
    restarted_task_ids: tuple[UUID4, ...] = ()
    reconciled_integration_ids: tuple[UUID4, ...] = ()
    stopped_sandbox_ids: tuple[UUID4, ...] = ()
    billing_fenced: bool = False
    repository_admitted: bool = True


class RecoveryService:
    def __init__(
        self, store: StateStore, manager: RepositoryManager, state_root: Path,
        session_id: UUID, owner: StateRootOwner,
        trial_verifier: TrialVerifier | None = None,
        sandbox_stop: Callable[[PreparedSandboxRun], None] | None = None,
    ) -> None:
        if session_id.version != 4:
            raise ValueError("recovery session must be UUID4")
        self.store = store
        self.manager = manager
        self.state_root = Path(state_root).resolve()
        self.session_id = session_id
        self.owner = owner
        self.trial_verifier = trial_verifier
        self.sandbox_stop = sandbox_stop or self._stop_windows_owned
        self.events = EventAppender(store.database)
        self.integrations = IntegrationStore(store.database)

    @staticmethod
    def _stop_windows_owned(prepared: PreparedSandboxRun) -> None:
        if (prepared.run_root / 'backend.json').exists():
            raise RecoveryFenceError('linux_recovery_requires_linux_backend',
                'Linux ownership requires the explicitly selected Linux recovery adapter')
        WindowsSandbox(prepared=prepared).stop_recovered_owned()

    def _require_owner(self) -> None:
        if (
            not self.owner.held
            or (self.owner.state_root != self.state_root and self.owner.state_root not in self.state_root.parents)
        ):
            raise RecoveryFenceError("owner_required", "recovery requires the state-root owner lock")
        inspect_directory(self.state_root, trusted_root=self.owner.state_root)

    def _event(self, project_id: UUID, event_type: str, payload: dict) -> None:
        project = self.store.get_project(project_id)
        if project is None:
            return
        self.events.append(EventDraft(
            event_id=uuid4(), project_id=project_id, entity_type="project",
            entity_id=project_id, event_type=event_type,
            entity_version=project.version, occurred_at=datetime.now(UTC),
            payload=payload,
        ))

    async def recover(self, project_id: UUID) -> RecoveryResult:
        self._require_owner()
        project = self.store.get_project(project_id)
        if project is None:
            raise RecoveryFenceError("project_missing", "project does not exist")
        if Path(project.repository_path).resolve() != self.manager.repository_root:
            raise RecoveryFenceError("repository_mismatch", "recovery manager belongs to another repository")
        try:
            billing_fenced = self._fence_billing(project_id)
            stopped = await self._stop_stale_sandboxes(project_id)
            records = tuple(
                self.integrations._from_row(row)
                for row in self.store.database.fetch_all(
                    "SELECT * FROM integrations WHERE project_id=? AND state IN ('preparing','verifying','ready') ORDER BY created_at,id",
                    (str(project_id),),
                )
            )
            if len(records) > 1:
                raise RecoveryFenceError("publication_ambiguous", "multiple unfinished publication intents require review")
            ready_trials: list[str] = []
            for record in records:
                if record.expected_old_sha != project.integration_tip:
                    raise RecoveryFenceError("repository_diverged", "publication intent does not bind the persisted integration tip")
                candidate = self._candidate_for_task(record.task_id)
                if candidate.commit_sha != record.candidate_sha:
                    raise RecoveryFenceError("candidate_evidence_invalid", "publication intent differs from the candidate record")
                if record.state is IntegrationState.READY:
                    assert record.trial_sha is not None
                    ready_trials.append(record.trial_sha)
            try:
                await asyncio.to_thread(
                    self.manager.admit_for_recovery,
                    integration_ref=project.integration_ref,
                    expected_initial_sha=project.initial_sha,
                    expected_integration_tip=project.integration_tip,
                    ready_trial_shas=tuple(ready_trials),
                )
            except RepositoryAdmissionError as exc:
                raise RecoveryFenceError("repository_diverged", "repository admission differs from persisted recovery evidence") from exc
            interrupted, restarted = await asyncio.to_thread(self._interrupt_stale_attempts, project_id)
            # Safe cleanup is permitted, but neither publication nor another
            # supervisor request may proceed across an unknown billing result.
            if billing_fenced:
                raise RecoveryFenceError("billing_unknown", "unresolved supervisor billing requires explicit operator reconciliation")
            reconciled = await self._recover_publications(project_id, records)
            result = RecoveryResult(
                project_id=project_id, interrupted_attempt_ids=interrupted,
                restarted_task_ids=restarted, reconciled_integration_ids=reconciled,
                stopped_sandbox_ids=stopped,
            )
            self._event(project_id, "recovery.completed", {
                "interrupted_attempt_ids": [str(item) for item in interrupted],
                "restarted_task_ids": [str(item) for item in restarted],
                "reconciled_integration_ids": [str(item) for item in reconciled],
                "stopped_sandbox_ids": [str(item) for item in stopped],
            })
            return result
        except RecoveryFenceError as exc:
            self._event(project_id, "recovery.fenced", {"code": exc.code, "detail": exc.detail})
            raise
        except RepositoryDivergedError as exc:
            fence = RecoveryFenceError("repository_diverged", "authoritative integration ref differs from the durable publication intent")
            self._event(project_id, "recovery.fenced", {"code": fence.code, "detail": fence.detail})
            raise fence from exc
        except (OSError, ValueError, LocalForgeError) as exc:
            fence = RecoveryFenceError("recovery_evidence_invalid", "durable recovery evidence failed validation")
            self._event(project_id, "recovery.fenced", {"code": fence.code, "detail": fence.detail})
            raise fence from exc

    def _fence_billing(self, project_id: UUID) -> bool:
        rows = self.store.database.fetch_all(
            "SELECT id FROM model_calls WHERE project_id=? AND role='supervisor' AND billing_state='reserved'",
            (str(project_id),),
        )
        for row in rows:
            call = self.store.get_model_call(UUID(row["id"]))
            assert call is not None
            self.store.update_model_call_billing(
                call.id, BillingUpdate(state=BillingState.UNKNOWN), expected_version=call.version,
            )
        # A reservation without a call row is also ambiguous: no durable sent
        # flag exists, so conservatively retain its full charge and fence.
        with self.store.database.transaction() as tx:
            tx.execute(
                "UPDATE budget_reservations SET state='unknown',version=version+1,updated_at=? WHERE project_id=? AND state='reserved'",
                (datetime.now(UTC).isoformat().replace("+00:00", "Z"), str(project_id)),
            )
        unknown = self.store.database.fetch_one(
            "SELECT 1 FROM budget_reservations WHERE project_id=? AND state='unknown' UNION SELECT 1 FROM model_calls WHERE project_id=? AND role='supervisor' AND billing_state='unknown' LIMIT 1",
            (str(project_id), str(project_id)),
        )
        return unknown is not None

    async def _stop_stale_sandboxes(self, project_id: UUID) -> tuple[UUID, ...]:
        parent = self.state_root / "sandbox-runs"
        if not parent.exists():
            return ()
        inspect_directory(parent, trusted_root=self.state_root)
        stopped: list[UUID] = []
        for run_root in sorted(parent.iterdir()):
            inspect_directory(run_root, trusted_root=parent)
            request_path = run_root / "input" / "request.json"
            if not request_path.exists():
                # Staging can crash before publishing any request; no guest
                # may be launched until request and ownership records exist.
                if (run_root / "ownership.json").exists():
                    raise RecoveryFenceError("sandbox_ownership_invalid", "Sandbox ownership lacks its staged request")
                continue
            data, _, _ = read_verified_regular_file(request_path, trusted_root=self.state_root, max_bytes=MAX_RECORD_BYTES)
            request = SandboxRequest.model_validate_json(data)
            attempt = self.store.get_attempt(request.attempt_id)
            task = self.store.get_task(attempt.task_id) if attempt else None
            if task is None or task.project_id != project_id:
                continue
            if request.session_id == self.session_id:
                continue
            if run_root.name != str(request.run_id):
                raise RecoveryFenceError("sandbox_ownership_invalid", "Sandbox run directory differs from its request ID")
            if not (run_root / "ownership.json").exists():
                # Old request records do not prove that this conductor owns a
                # guest. Never stop a guessed ID or silently run a new guest.
                raise RecoveryFenceError("sandbox_ownership_missing", "stale Sandbox request has no durable ownership reservation")
            ownership = read_record(
                run_root / "ownership.json", "sandbox_ownership", SandboxOwnershipRecord,
                state_root=self.state_root,
            )
            if (
                ownership.run_id != request.run_id
                or ownership.session_id != request.session_id
                or ownership.attempt_id != request.attempt_id
                or ownership.request_hash != request.request_hash
            ):
                raise RecoveryFenceError("sandbox_ownership_invalid", "Sandbox ownership differs from its staged request")
            if ownership.state == "stopped":
                continue
            prepared = PreparedSandboxRun(request, run_root, run_root / "input", run_root / "output")
            await asyncio.to_thread(self.sandbox_stop, prepared)
            # The injected stopper must satisfy the same durable postcondition.
            stopped_record = read_record(
                run_root / "ownership.json", "sandbox_ownership", SandboxOwnershipRecord,
                state_root=self.state_root,
            )
            if stopped_record.state != "stopped":
                raise RecoveryFenceError("sandbox_stop_unproven", "Sandbox stop did not record verified disappearance")
            stopped.append(request.run_id)
        return tuple(stopped)

    def _source(self, project_id: UUID, attempt: Attempt) -> SnapshotManifest:
        marker_path = self.manager.state_root / "worktree-markers" / project_id.hex / attempt.task_id.hex / f"{attempt.id.hex}.json"
        data, _, _ = read_verified_regular_file(marker_path, trusted_root=self.manager.state_root, max_bytes=MAX_RECORD_BYTES)
        marker = _WorkspaceMarker.model_validate_json(data)
        if (
            marker.project_id != project_id or marker.task_id != attempt.task_id
            or marker.attempt_id != attempt.id or marker.source_revision != attempt.base_sha
            or marker.path != attempt.workspace_path or not marker.materialized
        ):
            raise RecoveryFenceError("worktree_evidence_invalid", "attempt differs from its durable worktree marker")
        workspace = self.manager.create_attempt_workspace(
            operation_id=marker.operation_id, project_id=project_id,
            task_id=attempt.task_id, attempt_id=attempt.id, base_sha=attempt.base_sha,
        )
        if workspace.path != attempt.workspace_path:
            raise RecoveryFenceError("worktree_evidence_invalid", "attempt workspace is not the owned ID-derived path")
        base = self.manager.state_root / "exchanges" / project_id.hex / attempt.task_id.hex / attempt.id.hex / marker.operation_id.hex
        data, _, _ = read_verified_regular_file(base / "snapshot.json", trusted_root=self.manager.state_root, max_bytes=MAX_RECORD_BYTES)
        source = SnapshotManifest.model_validate_json(data)
        if (
            source.operation_id != marker.operation_id or source.project_id != project_id
            or source.task_id != attempt.task_id or source.attempt_id != attempt.id
            or source.source_revision != attempt.base_sha
            or source.manifest_hash != attempt.input_manifest_hash
            or Path(source.root_path) != base / "source"
        ):
            raise RecoveryFenceError("source_evidence_invalid", "original snapshot differs from the claimed attempt input")
        self._verify_snapshot(source, trusted_root=self.manager.state_root)
        task = self.store.get_task(attempt.task_id)
        if task is None:
            raise RecoveryFenceError("source_evidence_invalid", "source task is missing")
        validate_source_scope(self.manager, source, task)
        validate_repair_record(self.manager, self.store, self.state_root, task, attempt, source)
        return source

    @staticmethod
    def _verify_snapshot(snapshot: SnapshotManifest, *, trusted_root: Path) -> None:
        inspect_directory(Path(snapshot.root_path), trusted_root=trusted_root)
        observed = scan_workspace(Path(snapshot.root_path), allow_worktree_git_pointer=False)
        expected = {(entry.path, entry.sha256, entry.byte_length) for entry in snapshot.entries}
        actual = {(entry.path, entry.sha256, entry.byte_length) for entry in observed.files}
        if actual != expected:
            raise RecoveryFenceError("source_evidence_invalid", "snapshot inventory differs from its immutable manifest")

    def _interrupt_stale_attempts(self, project_id: UUID) -> tuple[tuple[UUID, ...], tuple[UUID, ...]]:
        rows = self.store.database.fetch_all(
            "SELECT attempts.* FROM attempts JOIN tasks ON tasks.id=attempts.task_id WHERE tasks.project_id=? AND attempts.status IN ('preparing','running','verifying') ORDER BY attempts.created_at,attempts.id",
            (str(project_id),),
        )
        stale = [StateStore._attempt_from_row(row) for row in rows if row["session_id"] != str(self.session_id)]
        # Validate every source before reopening any task. Worktree content is
        # retained; never re-export modified content as the original input.
        for attempt in stale:
            self._source(project_id, attempt)
            task = self.store.get_task(attempt.task_id)
            if task is None or task.status is not TaskStatus.ACTIVE or task.active_attempt_id != attempt.id:
                raise RecoveryFenceError("attempt_state_ambiguous", "stale attempt does not own its active task")
        restarted: list[UUID] = []
        with self.store.database.transaction() as tx:
            for attempt in stale:
                task = self.store.get_task(attempt.task_id)
                assert task is not None
                now = max(datetime.now(UTC), attempt.started_at or attempt.created_at)
                interrupted = Attempt.model_validate({
                    **attempt.model_dump(), "status": AttemptStatus.INTERRUPTED,
                    "started_at": attempt.started_at or now, "finished_at": now,
                    "version": attempt.version + 1,
                })
                pending = Task.model_validate({
                    **task.model_dump(), "status": TaskStatus.PENDING,
                    "active_attempt_id": None, "version": task.version + 1,
                    "next_action": "Resume with a new attempt after interrupted-session recovery.",
                })
                self.store.save_attempt(
                    interrupted, expected_version=attempt.version,
                    expected_session_id=attempt.session_id, transaction=tx,
                )
                self.store.save_task(
                    pending, self.store.get_task_dependencies(task.id, transaction=tx),
                    expected_version=task.version, transaction=tx,
                )
                restarted.append(task.id)
        return tuple(item.id for item in stale), tuple(restarted)

    def _candidate_for_task(self, task_id: UUID) -> CandidateCommit:
        task = self.store.get_task(task_id)
        if task is None or task.status not in {TaskStatus.CANDIDATE, TaskStatus.INTEGRATING}:
            raise RecoveryFenceError("candidate_evidence_invalid", "publication task is not a durable candidate")
        rows = self.store.database.fetch_all(
            "SELECT id FROM attempts WHERE task_id=? AND status='passed' AND candidate_ref IS NOT NULL", (str(task_id),),
        )
        candidates: list[CandidateCommit] = []
        for row in rows:
            attempt = self.store.get_attempt(UUID(row["id"]))
            assert attempt is not None
            path = record_path(self.state_root, "candidate", attempt.id)
            if not path.exists():
                raise RecoveryFenceError("candidate_evidence_missing", "passed candidate lacks its immutable recovery descriptor")
            candidate = read_record(path, "candidate", CandidateCommit, state_root=self.state_root)
            if candidate.commit_sha != task.candidate_sha:
                continue
            if (
                candidate.project_id != task.project_id or candidate.task_id != task.id
                or candidate.attempt_id != attempt.id or candidate.base_revision != task.base_sha
                or candidate.source_revision != attempt.base_sha
                or candidate.source_manifest_hash != attempt.input_manifest_hash
                or candidate.candidate_ref != attempt.candidate_ref
            ):
                raise RecoveryFenceError("candidate_evidence_invalid", "candidate recovery descriptor differs from persisted state")
            candidates.append(candidate)
        if len(candidates) != 1:
            raise RecoveryFenceError("candidate_evidence_invalid", "candidate does not have one unambiguous passed attempt")
        return candidates[0]

    def _validate_candidate_artifacts(self, candidate: CandidateCommit) -> None:
        attempt = self.store.get_attempt(candidate.attempt_id)
        assert attempt is not None
        source = self._source(candidate.project_id, attempt)
        frozen = read_record(
            record_path(self.state_root, "frozen", attempt.id), "frozen",
            SnapshotManifest, state_root=self.state_root,
        )
        exchange = read_record(
            record_path(self.state_root, "exchange", attempt.id), "exchange",
            ExchangeManifest, state_root=self.state_root,
        )
        if (
            frozen.attempt_id != candidate.attempt_id or frozen.project_id != candidate.project_id
            or frozen.task_id != candidate.task_id or frozen.operation_id != source.operation_id
            or candidate.operation_id != source.operation_id
            or frozen.source_revision != source.source_revision
            or Path(frozen.root_path) != self.state_root / "exchanges" / attempt.id.hex
            or exchange.operation_id != candidate.operation_id
            or exchange.project_id != candidate.project_id or exchange.task_id != candidate.task_id
            or exchange.attempt_id != candidate.attempt_id or exchange.source_revision != source.source_revision
            or exchange.source_manifest_hash != source.manifest_hash
            or exchange.entries != frozen.entries or exchange.exchange_path != frozen.root_path
            or exchange.manifest_hash != candidate.result_manifest_hash
        ):
            raise RecoveryFenceError("candidate_evidence_invalid", "candidate artifacts do not bind the original and frozen manifests")
        self._verify_snapshot(frozen, trusted_root=self.state_root)
        validate_source_scope(self.manager, frozen, self.store.get_task(attempt.task_id))
        tree_sha = git_tree_sha(Path(frozen.root_path), frozen.entries, oid_hex_length=len(candidate.tree_sha))
        if tree_sha != candidate.tree_sha:
            raise RecoveryFenceError("candidate_evidence_invalid", "candidate tree differs from its frozen verified inventory")

    async def _recover_publications(
        self, project_id: UUID, records: tuple[IntegrationRecord, ...],
    ) -> tuple[UUID, ...]:
        tasks = self.store.database.fetch_all(
            "SELECT id FROM tasks WHERE project_id=? AND status IN ('candidate','integrating') ORDER BY priority DESC,id",
            (str(project_id),),
        )
        # A READY ref may already be ahead of SQLite. Settle that exact intent
        # before preparing any other candidate against the authoritative tip.
        in_flight = {str(record.task_id) for record in records}
        tasks = sorted(tasks, key=lambda row: row["id"] not in in_flight)
        recovered: list[UUID] = []
        for task_row in tasks:
            self._require_owner()
            candidate = self._candidate_for_task(UUID(task_row["id"]))
            await asyncio.to_thread(self._validate_candidate_artifacts, candidate)
            if self.trial_verifier is None:
                raise RecoveryFenceError("verification_unavailable", "candidate recovery requires the protected trial verifier")
            publisher = IntegrationPublisher(
                self.manager, self.store.database, verifier=self.trial_verifier,
                state_store=self.store,
            )
            matching = tuple(record for record in records if record.task_id == candidate.task_id)
            if matching:
                record = matching[0]
                if record.state is IntegrationState.READY:
                    result = await asyncio.to_thread(publisher.reconcile, candidate, integration_id=record.id)
                else:
                    operation_id = IntegrationPublisher._operation_uuid(record.operation_key)
                    result = await asyncio.to_thread(
                        publisher.integrate, candidate, integration_id=record.id, operation_id=operation_id,
                    )
            else:
                task = self.store.get_task(candidate.task_id)
                if task is None or task.status is not TaskStatus.CANDIDATE:
                    raise RecoveryFenceError("publication_intent_missing", "integrating task has no durable publication intent")
                result = await asyncio.to_thread(
                    publisher.integrate, candidate, integration_id=uuid4(), operation_id=uuid4(),
                )
            recovered.append(result.integration_id)
        return tuple(recovered)
