from __future__ import annotations

import asyncio
import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from localforge.conductor.operations import AttemptCoordinator
from localforge.conductor.owner_lock import StateRootOwner
from localforge.conductor.recovery import RecoveryFenceError, RecoveryService
from localforge.conductor.recovery_records import (
    SandboxOwnershipRecord,
    read_record,
    record_path,
    write_record,
    write_sandbox_ownership,
)
from localforge.conductor.reducer import AttemptCompletion, PlanCompiler
from localforge.domain.attempt import AttemptStatus
from localforge.domain.events import BillingState
from localforge.domain.project import (
    Project,
    ProjectProfile,
    ProjectStatus,
    SupervisorPolicySnapshot,
)
from localforge.domain.task import TaskStatus
from localforge.errors import PersistenceError
from localforge.models.protocol import PlanAction, PlanTaskDraft
from localforge.persistence.sqlite import SQLiteStore
from localforge.persistence.store import (
    BudgetCaps,
    BudgetRequest,
    ModelCallRecord,
    StateStore,
)
from localforge.profiles import build_python_profile
from localforge.repository.exchange import (
    CandidateCommit,
    SnapshotEntry,
    build_exchange_manifest,
    build_snapshot_manifest,
)
from localforge.repository.integration import (
    IntegrationPublisher,
    VerificationAttestation,
    VerificationStatus,
)
from localforge.repository.manager import RepositoryManager
from localforge.sandbox.protocol import build_sandbox_request
from localforge.sandbox.windows import WindowsSandbox
from localforge.scheduler import ClaimInput, Scheduler
from localforge.tools.workspace import scan_workspace

# Reuse the deterministic Git fixture, not a model or a host test executor.
from tests.repository.conftest import clean_repository, run_git  # noqa: F401


class RecoveryScenario:
    def __init__(self, repo: Path, state: Path):
        self.repo, self.state = repo.resolve(), state.resolve()
        self.owner = StateRootOwner(self.state).acquire()
        self.manager = RepositoryManager(self.repo, self.state)
        admission = self.manager.admit(create_repo=False, integration_ref="refs/localforge/integration")
        self.db = SQLiteStore(self.state / "database")
        self.store = StateStore(self.db)
        self.session_id = uuid4()
        now = datetime.now(UTC)
        self.project = Project(
            id=uuid4(), objective="Recover safe work after conductor restart",
            repository_path=str(self.repo), profile=ProjectProfile.PYTHON_CLI,
            initial_sha=admission.initial_sha, integration_ref=admission.integration_ref,
            integration_tip=admission.integration_tip, plan_version=1,
            architecture_hash="a" * 64, policy_snapshot={},
            supervisor_policy=SupervisorPolicySnapshot(
                enabled=True, automatic=True, max_calls_per_project=6,
                max_input_tokens_per_call=1000, max_output_tokens_per_call=100,
                max_project_cost_usd=3,
            ), status=ProjectStatus.READY, version=0, created_at=now, updated_at=now,
        )
        self.store.create_project(self.project)
        plan = PlanAction(summary="one task", tasks=(PlanTaskDraft(
            key="test", title="change tracked file", description="Change tracked file",
            dependency_keys=(), write_scope=("tracked.txt",), required_check_ids=("pytest",), priority=1,
        ),))
        self.task = PlanCompiler().compile(self.project, plan, allowed_check_ids=("pytest",)).tasks[0]
        self.store.create_task(self.task)
        self.workspace = self.manager.create_attempt_workspace(
            operation_id=uuid4(), project_id=self.project.id, task_id=self.task.id,
            attempt_id=uuid4(), base_sha=self.project.integration_tip,
        )
        self.source = self.manager.export_snapshot(self.workspace)
        scheduler = Scheduler(
            self.store, session_id=self.session_id,
            claim_inputs={self.task.id: ClaimInput(
                self.source.manifest_hash, Path(self.workspace.path), self.workspace.attempt_id,
                self.workspace.operation_id, self.source.source_revision,
            )},
        )
        self.attempt = scheduler.claim_ready(self.project.id, 1)[0]
        self.verifications = []

    def close(self):
        self.db.close()
        self.owner.release()

    def verifier(self, trial):
        self.verifications.append(trial)
        return VerificationAttestation(
            verification_id=uuid4(), integration_id=trial.integration_id,
            attempt_id=trial.attempt_id, trial_sha=trial.trial_sha, tree_sha=trial.tree_sha,
            status=VerificationStatus.PASSED, policy_hash="a" * 64,
            environment_hash="b" * 64, verified_at=datetime.now(UTC),
        )

    def candidate(self):
        coordinator = AttemptCoordinator(self.store, conductor_session_id=self.session_id)
        coordinator.advance(self.attempt.id, AttemptStatus.RUNNING)
        coordinator.advance(self.attempt.id, AttemptStatus.VERIFYING)
        root = self.state / "exchanges" / self.attempt.id.hex
        shutil.copytree(self.source.root_path, root)
        (root / "tracked.txt").write_bytes(b"verified candidate\n")
        inventory = scan_workspace(root, allow_worktree_git_pointer=False)
        frozen = build_snapshot_manifest(
            operation_id=self.source.operation_id, project_id=self.project.id,
            task_id=self.task.id, attempt_id=self.attempt.id,
            source_revision=self.source.source_revision, root_path=root,
            entries=tuple(SnapshotEntry(path=item.path, sha256=item.sha256, byte_length=item.byte_length, mode=item.mode)
                          for item in inventory.files), created_at=datetime.now(UTC),
        )
        exchange = build_exchange_manifest(
            operation_id=self.source.operation_id, source=self.source,
            exchange_path=root, entries=frozen.entries, created_at=datetime.now(UTC),
        )
        imported = self.manager.import_changes(
            exchange, source=self.source, write_scope=self.task.write_scope,
            allowed_exchange_roots=(self.state / "exchanges",),
        )
        candidate = self.manager.create_candidate(imported, operation_id=self.source.operation_id, task_base_sha=self.attempt.base_sha)
        for kind, model in (("frozen", frozen), ("exchange", exchange), ("candidate", candidate)):
            write_record(record_path(self.state, kind, self.attempt.id), kind, model, state_root=self.state)
        current_task = self.store.get_task(self.task.id)
        coordinator.complete(
            AttemptCompletion(self.session_id, self.attempt.id, current_task.version, AttemptStatus.PASSED),
            candidate_sha=candidate.commit_sha, candidate_ref=candidate.candidate_ref,
        )
        return candidate

    def recover(self, *, verifier=True, stopper=None):
        # A fresh, unadmitted manager and fresh SQLite connection reproduce a
        # process restart, including the ref-ahead admission boundary.
        self.db.close()
        self.db = SQLiteStore(self.state / "database")
        self.store = StateStore(self.db)
        self.manager = RepositoryManager(self.repo, self.state)
        recovery = RecoveryService(
            self.store, self.manager, self.state, uuid4(), self.owner,
            trial_verifier=self.verifier if verifier else None, sandbox_stop=stopper,
        )
        return asyncio.run(recovery.recover(self.project.id))

    def reserve_supervisor(self):
        request = BudgetRequest(
            reservation_id=uuid4(), project_id=self.project.id,
            request_key=f"supervisor:{uuid4().hex}", reserved_input_tokens=100,
            reserved_output_tokens=20, reserved_cost_microusd=1000,
        )
        self.store.reserve_budget(request, BudgetCaps(
            max_calls_per_project=6, max_input_tokens_per_call=1000,
            max_output_tokens_per_call=100, max_project_cost_microusd=3_000_000,
            max_global_cost_microusd_per_day=10_000_000,
        ))
        now = datetime.now(UTC)
        call = ModelCallRecord(
            id=uuid4(), project_id=self.project.id, reservation_id=request.reservation_id,
            role="supervisor", provider="chatgpt", model="gpt-6-astra",
            request_key=request.request_key, reserved_input_tokens=100,
            reserved_output_tokens=20, reserved_cost_microusd=1000,
            price_snapshot={}, billing_state=BillingState.RESERVED,
            version=0, created_at=now, updated_at=now,
        )
        self.store.create_model_call(call)
        return call

    def another_candidate(self):
        original = (self.task, self.workspace, self.source, self.attempt)
        self.task = self.task.model_copy(update={"id": uuid4(), "priority": 100})
        self.store.create_task(self.task)
        self.workspace = self.manager.create_attempt_workspace(
            operation_id=uuid4(), project_id=self.project.id, task_id=self.task.id,
            attempt_id=uuid4(), base_sha=self.project.integration_tip,
        )
        self.source = self.manager.export_snapshot(self.workspace)
        scheduler = Scheduler(self.store, session_id=self.session_id, claim_inputs={
            self.task.id: ClaimInput(self.source.manifest_hash, Path(self.workspace.path),
                                    self.workspace.attempt_id, self.workspace.operation_id,
                                    self.source.source_revision),
        })
        self.attempt = scheduler.claim_ready(self.project.id, 1)[0]
        candidate = self.candidate()
        self.task, self.workspace, self.source, self.attempt = original
        return candidate

    def sandbox(self, *, owned=True):
        now = datetime.now(UTC)
        request = build_sandbox_request(
            run_id=uuid4(), operation_id=self.source.operation_id, session_id=self.session_id,
            attempt_id=self.attempt.id, nonce="0" * 64, source_revision=self.source.source_revision,
            tree_sha=self.project.initial_sha, source_manifest_hash=self.source.manifest_hash,
            policy=build_python_profile(), environment_entries=(SnapshotEntry(
                path="python/python.exe", sha256="c" * 64, byte_length=1,
            ),), runner_sha256="d" * 64, created_at=now, expires_at=now + timedelta(seconds=60),
            source_entries=self.source.entries, command_ids=("pytest",),
        )
        root = self.state / "sandbox-runs" / str(request.run_id)
        (root / "input").mkdir(parents=True)
        (root / "output").mkdir()
        (root / "input" / "request.json").write_text(request.model_dump_json(), encoding="utf-8")
        if owned:
            write_sandbox_ownership(root, SandboxOwnershipRecord(
                run_id=request.run_id, session_id=request.session_id, attempt_id=request.attempt_id,
                request_hash=request.request_hash, state="start_reserved", created_at=now,
            ))
        return request, root


@pytest.fixture
def scenario(clean_repository, tmp_path):  # noqa: F811 - imported pytest fixture
    instance = RecoveryScenario(clean_repository, tmp_path / "state")
    try:
        yield instance
    finally:
        instance.close()


def test_recovery_requires_owner_before_mutating_billing(scenario):
    call = scenario.reserve_supervisor()
    scenario.owner.release()
    service = RecoveryService(scenario.store, scenario.manager, scenario.state, uuid4(), scenario.owner)
    with pytest.raises(RecoveryFenceError, match="owner lock") as caught:
        asyncio.run(service.recover(scenario.project.id))
    assert caught.value.code == "owner_required"
    assert scenario.store.get_model_call(call.id).billing_state is BillingState.RESERVED


@pytest.mark.parametrize("status", [AttemptStatus.PREPARING, AttemptStatus.RUNNING, AttemptStatus.VERIFYING])
def test_restart_interrupts_old_session_and_preserves_original_snapshot(scenario, status):
    original_bytes = (Path(scenario.source.root_path) / "tracked.txt").read_bytes()
    coordinator = AttemptCoordinator(scenario.store, conductor_session_id=scenario.session_id)
    if status in {AttemptStatus.RUNNING, AttemptStatus.VERIFYING}:
        coordinator.advance(scenario.attempt.id, AttemptStatus.RUNNING)
    if status is AttemptStatus.VERIFYING:
        coordinator.advance(scenario.attempt.id, AttemptStatus.VERIFYING)
    (Path(scenario.workspace.path) / "tracked.txt").write_bytes(b"unfinished retained work\n")
    result = scenario.recover()
    assert result.interrupted_attempt_ids == (scenario.attempt.id,)
    assert result.restarted_task_ids == (scenario.task.id,)
    old = scenario.store.get_attempt(scenario.attempt.id)
    assert old.status is AttemptStatus.INTERRUPTED
    assert old.session_id == scenario.session_id
    assert scenario.store.get_task(scenario.task.id).status is TaskStatus.PENDING
    assert (Path(scenario.source.root_path) / "tracked.txt").read_bytes() == original_bytes
    assert (Path(scenario.workspace.path) / "tracked.txt").read_bytes() == b"unfinished retained work\n"
    # Repeated recovery never re-interrupts or consumes another attempt.
    assert scenario.recover().interrupted_attempt_ids == ()


def test_current_session_attempt_is_not_interrupted(scenario):
    service = RecoveryService(scenario.store, scenario.manager, scenario.state, scenario.session_id, scenario.owner)
    result = asyncio.run(service.recover(scenario.project.id))
    assert result.interrupted_attempt_ids == ()
    assert scenario.store.get_attempt(scenario.attempt.id).status is AttemptStatus.PREPARING


def test_resumed_scheduler_claim_creates_a_new_attempt_and_session(scenario):
    scenario.recover()
    fresh_session = uuid4()
    workspace = scenario.manager.create_attempt_workspace(
        operation_id=uuid4(), project_id=scenario.project.id, task_id=scenario.task.id,
        attempt_id=uuid4(), base_sha=scenario.project.integration_tip,
    )
    source = scenario.manager.export_snapshot(workspace)
    scheduler = Scheduler(scenario.store, session_id=fresh_session, claim_inputs={
        scenario.task.id: ClaimInput(source.manifest_hash, Path(workspace.path), workspace.attempt_id,
                                    workspace.operation_id, source.source_revision),
    })
    resumed = scheduler.claim_ready(scenario.project.id, 1)[0]
    assert resumed.id != scenario.attempt.id
    assert resumed.ordinal == 2 and resumed.previous_attempt_id == scenario.attempt.id
    assert resumed.session_id == fresh_session
    assert scenario.store.get_attempt(scenario.attempt.id).session_id == scenario.session_id


def test_orphan_budget_reservation_retains_charge_and_fences(scenario):
    call = scenario.reserve_supervisor()
    with scenario.db.transaction() as tx:
        tx.execute("DELETE FROM model_calls WHERE id=?", (str(call.id),))
    with pytest.raises(RecoveryFenceError) as caught:
        scenario.recover()
    assert caught.value.code == "billing_unknown"
    assert scenario.store.get_budget_reservation(call.reservation_id).state.value == "unknown"


def test_tampered_original_snapshot_fences_before_reopening(scenario):
    (Path(scenario.source.root_path) / "tracked.txt").write_bytes(b"changed original\n")
    with pytest.raises(RecoveryFenceError) as caught:
        scenario.recover()
    assert caught.value.code == "source_evidence_invalid"
    assert scenario.store.get_attempt(scenario.attempt.id).status is AttemptStatus.PREPARING


def test_reserved_supervisor_becomes_unknown_and_never_replayed(scenario):
    call = scenario.reserve_supervisor()
    with pytest.raises(RecoveryFenceError) as caught:
        scenario.recover()
    assert caught.value.code == "billing_unknown"
    assert scenario.store.get_model_call(call.id).billing_state is BillingState.UNKNOWN
    reservation = scenario.store.get_budget_reservation(call.reservation_id)
    assert reservation.state.value == "unknown" and reservation.reserved_cost_microusd == 1000
    assert scenario.store.get_attempt(scenario.attempt.id).status is AttemptStatus.INTERRUPTED
    with pytest.raises(RecoveryFenceError) as repeated:
        scenario.recover()
    assert repeated.value.code == "billing_unknown"
    assert len(scenario.store.database.fetch_all("SELECT id FROM model_calls")) == 1


@pytest.mark.parametrize("boundary", ["after_preparing", "after_verifying", "after_ready", "after_ref_publication"])
def test_restart_reconciles_exact_durable_publication(scenario, boundary):
    candidate = scenario.candidate()
    integration_id = uuid4()

    def crash(stage):
        if stage == boundary:
            raise RuntimeError("injected crash")

    publisher = IntegrationPublisher(scenario.manager, scenario.db, verifier=scenario.verifier, fault_hook=crash)
    with pytest.raises(RuntimeError, match="injected crash"):
        publisher.integrate(candidate, integration_id=integration_id, operation_id=uuid4())
    calls_before = len(scenario.verifications)
    result = scenario.recover()
    assert result.reconciled_integration_ids == (integration_id,)
    assert scenario.store.get_task(scenario.task.id).status is TaskStatus.INTEGRATED
    project = scenario.store.get_project(scenario.project.id)
    assert scenario.manager.read_ref(project.integration_ref) == project.integration_tip
    assert len(scenario.verifications) == calls_before + (boundary != "after_ref_publication")
    assert scenario.recover().reconciled_integration_ids == ()


def test_candidate_without_publication_intent_is_verified_then_published(scenario):
    candidate = scenario.candidate()
    result = scenario.recover()
    assert len(result.reconciled_integration_ids) == 1
    assert scenario.store.get_task(candidate.task_id).status is TaskStatus.INTEGRATED
    assert len(scenario.verifications) == 1


def test_missing_candidate_descriptor_cannot_infer_success_from_private_ref(scenario):
    candidate = scenario.candidate()
    record_path(scenario.state, "candidate", candidate.attempt_id).unlink()
    with pytest.raises(RecoveryFenceError) as caught:
        scenario.recover()
    assert caught.value.code == "candidate_evidence_missing"
    assert scenario.store.get_task(candidate.task_id).status is TaskStatus.CANDIDATE


def test_unexpected_authoritative_ref_fences_and_preserves_candidate(scenario, run_git):  # noqa: F811
    candidate = scenario.candidate()
    tree = run_git(scenario.repo, "rev-parse", "HEAD^{tree}").stdout.strip()
    other = run_git(scenario.repo, "commit-tree", tree, "-p", scenario.project.initial_sha, "-m", "unexpected change").stdout.strip()
    scenario.manager.update_ref(scenario.project.integration_ref, other, scenario.project.integration_tip, message="test divergence")
    with pytest.raises(RecoveryFenceError) as caught:
        scenario.recover()
    assert caught.value.code == "repository_diverged"
    assert scenario.store.get_task(candidate.task_id).status is TaskStatus.CANDIDATE
    assert scenario.manager.repository is None


def test_unknown_billing_blocks_verified_candidate_publication(scenario):
    candidate = scenario.candidate()
    scenario.reserve_supervisor()
    with pytest.raises(RecoveryFenceError) as caught:
        scenario.recover()
    assert caught.value.code == "billing_unknown"
    assert scenario.manager.read_ref(scenario.project.integration_ref) == scenario.project.integration_tip
    assert scenario.store.get_task(candidate.task_id).status is TaskStatus.CANDIDATE
    assert scenario.verifications == []


def test_candidate_checksum_tamper_is_fenced(scenario):
    candidate = scenario.candidate()
    path = record_path(scenario.state, "candidate", candidate.attempt_id)
    document = json.loads(path.read_bytes())
    document["document"]["tree_sha"] = "0" * 40
    path.write_text(json.dumps(document, sort_keys=True, separators=(",", ":")), encoding="utf-8")
    with pytest.raises(RecoveryFenceError) as caught:
        scenario.recover()
    assert caught.value.code == "recovery_evidence_invalid"


def test_immutable_record_roundtrip_and_different_write_rejected(scenario):
    candidate = scenario.candidate()
    path = record_path(scenario.state, "candidate", candidate.attempt_id)
    assert read_record(path, "candidate", CandidateCommit, state_root=scenario.state) == candidate
    write_record(path, "candidate", candidate, state_root=scenario.state)
    with pytest.raises(PersistenceError, match="immutable"):
        write_record(path, "candidate", candidate.model_copy(update={"tree_sha": "0" * 40}), state_root=scenario.state)


def test_only_proven_stale_sandbox_is_stopped(scenario):
    request, root = scenario.sandbox()
    stopped = []

    def stopper(prepared):
        stopped.append(prepared.request.run_id)
        backend = WindowsSandbox(prepared=prepared)
        live = {str(request.run_id), str(uuid4())}

        def cli(*args, **kwargs):
            if args[0] == "list":
                return [{"Id": item} for item in live]
            assert args == ("stop", "--id", str(request.run_id))
            live.remove(str(request.run_id))

        backend._cli = cli
        backend.stop_recovered_owned()
        assert len(live) == 1  # unrelated guest is never stopped

    result = scenario.recover(stopper=stopper)
    assert stopped == [request.run_id] and result.stopped_sandbox_ids == (request.run_id,)
    ownership = read_record(root / "ownership.json", "sandbox_ownership", SandboxOwnershipRecord, state_root=scenario.state)
    assert ownership.state == "stopped"
    assert scenario.recover(stopper=stopper).stopped_sandbox_ids == ()
    assert stopped == [request.run_id]


def test_missing_sandbox_ownership_never_stops_guessed_id(scenario):
    scenario.sandbox(owned=False)
    with pytest.raises(RecoveryFenceError) as caught:
        scenario.recover(stopper=lambda prepared: pytest.fail("must not stop unknown guest"))
    assert caught.value.code == "sandbox_ownership_missing"


def test_candidate_ref_change_fences_without_publication(scenario):
    candidate = scenario.candidate()
    scenario.manager.update_ref(candidate.candidate_ref, scenario.project.initial_sha,
                                candidate.commit_sha, message="test candidate ref changed")
    with pytest.raises(RecoveryFenceError) as caught:
        scenario.recover()
    assert caught.value.code == "recovery_evidence_invalid"
    assert scenario.manager.read_ref(scenario.project.integration_ref) == scenario.project.integration_tip


def test_frozen_candidate_bytes_changed_fence(scenario):
    candidate = scenario.candidate()
    (scenario.state / "exchanges" / candidate.attempt_id.hex / "tracked.txt").write_bytes(b"changed after verification\n")
    with pytest.raises(RecoveryFenceError) as caught:
        scenario.recover()
    assert caught.value.code == "source_evidence_invalid"
    assert scenario.store.get_task(candidate.task_id).status is TaskStatus.CANDIDATE


def test_protected_verifier_required_for_unpublished_candidate(scenario):
    candidate = scenario.candidate()
    with pytest.raises(RecoveryFenceError) as caught:
        scenario.recover(verifier=False)
    assert caught.value.code == "verification_unavailable"
    assert scenario.store.get_task(candidate.task_id).status is TaskStatus.CANDIDATE


def test_worktree_marker_tamper_fences_before_reopen(scenario):
    marker = Path(scenario.workspace.marker_path)
    document = json.loads(marker.read_bytes())
    document["source_revision"] = "0" * 40
    marker.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(RecoveryFenceError) as caught:
        scenario.recover()
    assert caught.value.code == "recovery_evidence_invalid"
    assert scenario.store.get_attempt(scenario.attempt.id).status is AttemptStatus.PREPARING


def test_sandbox_stop_requires_durable_disappearance_evidence(scenario):
    scenario.sandbox()
    with pytest.raises(RecoveryFenceError) as caught:
        scenario.recover(stopper=lambda prepared: None)
    assert caught.value.code == "sandbox_stop_unproven"


def test_sandbox_recovery_checks_request_ownership_identity(scenario):
    request, root = scenario.sandbox()
    previous = read_record(root / "ownership.json", "sandbox_ownership", SandboxOwnershipRecord, state_root=scenario.state)
    (root / "ownership.json").unlink()
    write_sandbox_ownership(root, previous.model_copy(update={"request_hash": "a" * 64}))
    with pytest.raises(RecoveryFenceError) as caught:
        scenario.recover(stopper=lambda prepared: pytest.fail("mismatched ownership must never stop a guest"))
    assert caught.value.code == "sandbox_ownership_invalid"


def test_recovery_accepts_project_child_of_locked_state_root(scenario):
    scenario.owner.release()
    scenario.owner = StateRootOwner(scenario.state.parent).acquire()
    assert scenario.recover().interrupted_attempt_ids == (scenario.attempt.id,)


def test_ready_publication_settles_before_higher_priority_unpublished_candidate(scenario):
    first = scenario.candidate()
    second = scenario.another_candidate()
    integration_id = uuid4()

    def crash(stage):
        if stage == "after_ref_publication":
            raise RuntimeError("injected crash")

    publisher = IntegrationPublisher(scenario.manager, scenario.db,
                                     verifier=scenario.verifier, fault_hook=crash)
    with pytest.raises(RuntimeError, match="injected crash"):
        publisher.integrate(first, integration_id=integration_id, operation_id=uuid4())
    result = scenario.recover()
    assert result.reconciled_integration_ids[0] == integration_id
    assert len(result.reconciled_integration_ids) == 2
    assert scenario.store.get_task(first.task_id).status is TaskStatus.INTEGRATED
    assert scenario.store.get_task(second.task_id).status is TaskStatus.INTEGRATED
