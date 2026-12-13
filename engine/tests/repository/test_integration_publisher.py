from __future__ import annotations

import hashlib
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable
from uuid import UUID, uuid4

import pytest

from localforge.domain.attempt import Attempt, AttemptKind, AttemptStatus
from localforge.domain.project import (
    Project,
    ProjectProfile,
    ProjectStatus,
    SupervisorPolicySnapshot,
)
from localforge.domain.task import (
    AcceptanceCriterion,
    Task,
    TaskContract,
    TaskKind,
    TaskStatus,
    ValidationPolicy,
)
from localforge.errors import (
    IntegrationConflictError,
    IntegrationVerificationError,
    PersistenceError,
    RepositoryDivergedError,
)
from localforge.observability.events import EventAppender
from localforge.persistence.sqlite import SQLiteStore
from localforge.persistence.store import StateStore
from localforge.repository.exchange import (
    CandidateBuilder,
    CandidateCommit,
    ExchangeLimits,
    ExchangeValidator,
    GitTreeReader,
    SnapshotEntry,
    build_exchange_manifest,
)
from localforge.repository.integration import (
    IntegrationPublisher,
    IntegrationState,
    IntegrationStore,
    TrialCommit,
    VerificationAttestation,
    VerificationStatus,
)
from localforge.repository.manager import RepositoryManager

NOW = datetime(2026, 9, 19, tzinfo=timezone.utc)
INTEGRATION_REF = "refs/localforge/integration"
POLICY_HASH = "a" * 64
ENVIRONMENT_HASH = "b" * 64
VERIFICATION_ID = UUID("10000000-0000-4000-8000-000000000001")


class InjectedCrash(RuntimeError):
    pass


class FakeVerifier:
    """Deterministic local verifier; it never invokes a model or external process."""

    def __init__(self, mode: str = "passed") -> None:
        self.mode = mode
        self.calls: list[TrialCommit] = []

    def __call__(self, trial: TrialCommit) -> VerificationAttestation:
        self.calls.append(trial)
        trial_sha = trial.trial_sha
        if self.mode == "mismatched":
            replacement = "0" if trial_sha[0] != "0" else "1"
            trial_sha = replacement + trial_sha[1:]
        return VerificationAttestation(
            verification_id=VERIFICATION_ID,
            integration_id=trial.integration_id,
            attempt_id=trial.attempt_id,
            trial_sha=trial_sha,
            tree_sha=trial.tree_sha,
            status=(
                VerificationStatus.FAILED
                if self.mode == "failed"
                else VerificationStatus.PASSED
            ),
            policy_hash=POLICY_HASH,
            environment_hash=ENVIRONMENT_HASH,
            verified_at=NOW,
        )


@dataclass(frozen=True, slots=True)
class PersistedCandidate:
    candidate: CandidateCommit
    task: Task
    attempt: Attempt


class Scenario:
    def __init__(self, repository: Path, state_root: Path, run_git: Callable[..., object]):
        self.repository = repository.resolve()
        self.state_root = state_root.resolve()
        self.run_git = run_git
        self.manager = RepositoryManager(
            self.repository,
            self.state_root,
            clock=lambda: NOW,
        )
        admission = self.manager.admit(
            create_repo=False,
            integration_ref=INTEGRATION_REF,
        )
        self.initial_sha = admission.initial_sha
        self.project_id = uuid4()
        self.database = SQLiteStore(self.state_root / "database")
        self.store = StateStore(self.database, clock=lambda: NOW)
        self.project: Project | None = None

    def close(self) -> None:
        self.database.close()

    def build_candidate(
        self,
        label: str,
        *,
        tracked_content: bytes,
        additions: dict[str, bytes] | None = None,
    ) -> CandidateCommit:
        task_id = uuid4()
        attempt_id = uuid4()
        workspace = self.manager.create_attempt_workspace(
            operation_id=uuid4(),
            project_id=self.project_id,
            task_id=task_id,
            attempt_id=attempt_id,
            base_sha=self.initial_sha,
        )
        source = self.manager.export_snapshot(workspace)
        exchange_root = (self.state_root / "exchange-results" / label).resolve()
        exchange_root.mkdir(parents=True)
        contents: dict[str, bytes] = {}
        modes: dict[str, str] = {}
        for source_entry in source.entries:
            contents[source_entry.path] = (
                Path(source.root_path)
                .joinpath(*source_entry.path.split("/"))
                .read_bytes()
            )
            modes[source_entry.path] = source_entry.mode
        contents["tracked.txt"] = tracked_content
        for path, content in (additions or {}).items():
            contents[path] = content
            modes[path] = "100644"

        entries: list[SnapshotEntry] = []
        for path, content in contents.items():
            destination = exchange_root.joinpath(*path.split("/"))
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(content)
            entries.append(
                SnapshotEntry(
                    path=path,
                    sha256=hashlib.sha256(content).hexdigest(),
                    byte_length=len(content),
                    mode=modes[path],
                )
            )
        operation_id = uuid4()
        exchange = build_exchange_manifest(
            operation_id=operation_id,
            source=source,
            exchange_path=exchange_root,
            entries=entries,
            created_at=NOW,
        )
        write_scope = tuple(
            sorted(contents, key=lambda item: item.encode("utf-8"))
        )
        imported = ExchangeValidator(self.manager, clock=lambda: NOW).import_changes(
            exchange,
            source=source,
            write_scope=write_scope,
        )
        return CandidateBuilder(self.manager).create(
            imported,
            operation_id=operation_id,
            task_base_sha=self.initial_sha,
        )

    def advance_integration(self, *, conflict: bool) -> str:
        if conflict:
            (self.repository / "tracked.txt").write_bytes(
                b"integration-side change\n"
            )
            self.run_git(self.repository, "add", "--", "tracked.txt")
        else:
            (self.repository / "integration-only.txt").write_bytes(
                b"integration-side file\n"
            )
            self.run_git(self.repository, "add", "--", "integration-only.txt")
        self.run_git(self.repository, "commit", "--quiet", "-m", "advance integration")
        advanced = self.run_git(self.repository, "rev-parse", "HEAD").stdout.strip()
        self.manager.update_ref(
            INTEGRATION_REF,
            advanced,
            self.manager.read_ref(INTEGRATION_REF),
            message="test: advance integration ref",
        )
        return advanced

    def persist_project(self, integration_tip: str | None = None) -> Project:
        tip = integration_tip or self.initial_sha
        project = Project(
            id=self.project_id,
            objective="Exercise durable integration publication",
            repository_path=str(self.repository),
            profile=ProjectProfile.PYTHON_CLI,
            initial_sha=self.initial_sha,
            integration_ref=INTEGRATION_REF,
            integration_tip=tip,
            plan_version=1,
            architecture_hash="c" * 64,
            policy_snapshot={},
            supervisor_policy=SupervisorPolicySnapshot(
                enabled=False,
                automatic=False,
                max_calls_per_project=0,
                max_input_tokens_per_call=1,
                max_output_tokens_per_call=1,
                max_project_cost_usd=0,
            ),
            status=ProjectStatus.RUNNING,
            version=0,
            created_at=NOW,
            updated_at=NOW,
        )
        self.store.create_project(project)
        self.project = project
        return project

    def persist_candidate(self, candidate: CandidateCommit) -> PersistedCandidate:
        task = Task(
            id=candidate.task_id,
            project_id=candidate.project_id,
            kind=TaskKind.IMPLEMENTATION,
            description="Publish the verified candidate",
            priority=1,
            contract=TaskContract(
                objective="Publish candidate",
                expected_output="Verified integration ref",
            ),
            acceptance_criteria=(
                AcceptanceCriterion(id="verified", description="Trial verification passes"),
            ),
            write_scope=("tracked.txt",),
            validation_policy=ValidationPolicy(required_command_ids=("tests",)),
            base_sha=candidate.base_revision,
            candidate_sha=candidate.commit_sha,
            status=TaskStatus.CANDIDATE,
            version=0,
        )
        attempt = Attempt(
            id=candidate.attempt_id,
            task_id=candidate.task_id,
            ordinal=1,
            kind=AttemptKind.INITIAL,
            base_sha=candidate.source_revision,
            input_manifest_hash=candidate.source_manifest_hash,
            workspace_path=str(
                (self.state_root / "attempt-records" / candidate.attempt_id.hex).resolve()
            ),
            session_id=uuid4(),
            status=AttemptStatus.PASSED,
            candidate_ref=candidate.candidate_ref,
            version=0,
            created_at=NOW,
            started_at=NOW,
            finished_at=NOW,
        )
        self.store.create_task(task)
        self.store.create_attempt(attempt)
        return PersistedCandidate(candidate=candidate, task=task, attempt=attempt)

    def prepare(
        self,
        candidate: CandidateCommit,
        *,
        integration_tip: str | None = None,
    ) -> PersistedCandidate:
        self.persist_project(integration_tip)
        return self.persist_candidate(candidate)

    def publisher(
        self,
        verifier: FakeVerifier,
        *,
        fault_hook: Callable[[str], None] | None = None,
    ) -> IntegrationPublisher:
        return IntegrationPublisher(
            self.manager,
            self.database,
            verifier=verifier,
            state_store=self.store,
            clock=lambda: NOW,
            fault_hook=fault_hook,
        )


@pytest.fixture
def scenario(
    tmp_path: Path,
    clean_repository: Path,
    run_git: Callable[..., object],
) -> Scenario:
    value = Scenario(clean_repository, tmp_path / "publisher-state", run_git)
    try:
        yield value
    finally:
        value.close()


def _record(scenario: Scenario, integration_id: UUID):
    record = IntegrationStore(scenario.database).get(integration_id)
    assert record is not None
    return record


def _integrate(
    scenario: Scenario,
    candidate: CandidateCommit,
    verifier: FakeVerifier,
    *,
    fault_hook: Callable[[str], None] | None = None,
):
    integration_id = uuid4()
    operation_id = uuid4()
    result = scenario.publisher(verifier, fault_hook=fault_hook).integrate(
        candidate,
        integration_id=integration_id,
        operation_id=operation_id,
    )
    return integration_id, operation_id, result


def test_direct_publication_persists_verified_ref_task_project_and_events(
    scenario: Scenario,
) -> None:
    candidate = scenario.build_candidate(
        "direct", tracked_content=b"direct candidate\n"
    )
    persisted = scenario.prepare(candidate)
    verifier = FakeVerifier()

    integration_id, _, result = _integrate(scenario, candidate, verifier)

    assert result.trial_sha == candidate.commit_sha
    assert result.published_sha == candidate.commit_sha
    assert result.tree_sha == candidate.tree_sha
    assert result.verification_ids == (VERIFICATION_ID,)
    assert result.recovered is False
    assert scenario.manager.read_ref(INTEGRATION_REF) == candidate.commit_sha
    record = _record(scenario, integration_id)
    assert record.state is IntegrationState.PUBLISHED
    assert record.published_sha == candidate.commit_sha
    task = scenario.store.get_task(persisted.task.id)
    assert task is not None
    assert task.status is TaskStatus.INTEGRATED
    assert task.integrated_sha == candidate.commit_sha
    project = scenario.store.get_project(scenario.project_id)
    assert project is not None
    assert project.integration_tip == candidate.commit_sha
    assert [event.event_type for event in EventAppender(scenario.database).list_project(project.id)] == [
        "integration_intent_created",
        "integration_published",
    ]


def test_published_retry_revalidates_candidate_attempt_provenance(
    scenario: Scenario,
) -> None:
    candidate = scenario.build_candidate(
        "published-forged-attempt", tracked_content=b"published candidate\n"
    )
    scenario.prepare(candidate)
    integration_id, operation_id, _ = _integrate(
        scenario, candidate, FakeVerifier()
    )
    forged = candidate.model_copy(update={"attempt_id": uuid4()})

    with pytest.raises(PersistenceError, match="candidate project, task, or attempt"):
        scenario.publisher(FakeVerifier()).integrate(
            forged,
            integration_id=integration_id,
            operation_id=operation_id,
        )


def test_integration_rejects_forged_source_manifest_provenance(
    scenario: Scenario,
) -> None:
    candidate = scenario.build_candidate(
        "forged-source-manifest", tracked_content=b"candidate content\n"
    )
    scenario.prepare(candidate)
    replacement = "0" if candidate.source_manifest_hash[0] != "0" else "1"
    forged = candidate.model_copy(
        update={
            "source_manifest_hash": replacement
            + candidate.source_manifest_hash[1:]
        }
    )

    with pytest.raises(IntegrationVerificationError, match="source manifest"):
        scenario.publisher(FakeVerifier()).integrate(
            forged,
            integration_id=uuid4(),
            operation_id=uuid4(),
        )

    assert scenario.manager.read_ref(INTEGRATION_REF) == scenario.initial_sha


def test_published_retry_rejects_git_ref_database_divergence(
    scenario: Scenario,
) -> None:
    candidate = scenario.build_candidate(
        "published-ref-divergence", tracked_content=b"published candidate\n"
    )
    scenario.prepare(candidate)
    integration_id, operation_id, _ = _integrate(
        scenario, candidate, FakeVerifier()
    )
    foreign = scenario.advance_integration(conflict=False)

    with pytest.raises(RepositoryDivergedError, match="differs"):
        scenario.publisher(FakeVerifier()).integrate(
            candidate,
            integration_id=integration_id,
            operation_id=operation_id,
        )

    assert scenario.manager.read_ref(INTEGRATION_REF) == foreign


def test_new_operation_after_publication_cannot_move_known_good_ref(
    scenario: Scenario,
) -> None:
    candidate = scenario.build_candidate(
        "duplicate-published-operation", tracked_content=b"published candidate\n"
    )
    scenario.prepare(candidate)
    _integrate(scenario, candidate, FakeVerifier())
    known_good = scenario.manager.read_ref(INTEGRATION_REF)

    with pytest.raises(
        IntegrationVerificationError,
        match="new integration operation requires a candidate task",
    ):
        scenario.publisher(FakeVerifier()).integrate(
            candidate,
            integration_id=uuid4(),
            operation_id=uuid4(),
        )

    assert scenario.manager.read_ref(INTEGRATION_REF) == known_good
    assert len(
        IntegrationStore(scenario.database).list_by_state(
            scenario.project_id, IntegrationState.PUBLISHED
        )
    ) == 1


def test_divergent_nonconflicting_candidate_builds_clean_single_parent_trial(
    scenario: Scenario,
) -> None:
    candidate = scenario.build_candidate(
        "divergent-clean", tracked_content=b"candidate-side change\n"
    )
    advanced = scenario.advance_integration(conflict=False)
    scenario.prepare(candidate, integration_tip=advanced)
    verifier = FakeVerifier()

    integration_id, _, result = _integrate(scenario, candidate, verifier)

    assert result.trial_sha != candidate.commit_sha
    assert result.published_sha == result.trial_sha
    repository = scenario.manager.require_admitted()
    parents = (
        scenario.manager.plumbing(
            repository, ["rev-list", "--parents", "-n", "1", result.trial_sha]
        )
        .stdout.decode("ascii")
        .strip()
        .split()
    )
    assert parents == [result.trial_sha, advanced]
    reader = GitTreeReader(scenario.manager)
    contents = {
        entry.path: reader.blob(entry)
        for entry in reader.entries(result.tree_sha, limits=ExchangeLimits())
    }
    assert contents["tracked.txt"] == b"candidate-side change\n"
    assert contents["integration-only.txt"] == b"integration-side file\n"
    assert _record(scenario, integration_id).state is IntegrationState.PUBLISHED


def test_merge_conflict_rejects_record_and_returns_task_to_pending(
    scenario: Scenario,
) -> None:
    candidate = scenario.build_candidate(
        "conflict", tracked_content=b"candidate-side conflict\n"
    )
    advanced = scenario.advance_integration(conflict=True)
    persisted = scenario.prepare(candidate, integration_tip=advanced)
    integration_id = uuid4()

    with pytest.raises(IntegrationConflictError):
        scenario.publisher(FakeVerifier()).integrate(
            candidate,
            integration_id=integration_id,
            operation_id=uuid4(),
        )

    assert scenario.manager.read_ref(INTEGRATION_REF) == advanced
    assert _record(scenario, integration_id).state is IntegrationState.REJECTED
    task = scenario.store.get_task(persisted.task.id)
    assert task is not None
    assert task.status is TaskStatus.PENDING
    assert task.integrated_sha is None


@pytest.mark.parametrize("mode", ["failed", "mismatched"])
def test_failed_or_mismatched_verification_never_publishes(
    scenario: Scenario,
    mode: str,
) -> None:
    candidate = scenario.build_candidate(
        f"verification-{mode}", tracked_content=f"{mode}\n".encode()
    )
    persisted = scenario.prepare(candidate)
    integration_id = uuid4()

    with pytest.raises(IntegrationVerificationError):
        scenario.publisher(FakeVerifier(mode)).integrate(
            candidate,
            integration_id=integration_id,
            operation_id=uuid4(),
        )

    assert scenario.manager.read_ref(INTEGRATION_REF) == scenario.initial_sha
    record = _record(scenario, integration_id)
    assert record.state is IntegrationState.REJECTED
    assert record.published_sha is None
    task = scenario.store.get_task(persisted.task.id)
    assert task is not None
    assert task.status is TaskStatus.PENDING


def test_ready_intent_and_event_are_durable_before_ref_cas(
    scenario: Scenario,
) -> None:
    candidate = scenario.build_candidate(
        "ready-before-cas", tracked_content=b"ready intent\n"
    )
    persisted = scenario.prepare(candidate)
    integration_id = uuid4()
    observed: dict[str, object] = {}

    def stop_after_ready(boundary: str) -> None:
        if boundary != "after_ready":
            return
        observed["record"] = IntegrationStore(scenario.database).get(integration_id)
        observed["ref"] = scenario.manager.read_ref(INTEGRATION_REF)
        observed["events"] = EventAppender(scenario.database).list_project(
            scenario.project_id
        )
        raise InjectedCrash("stop before CAS")

    with pytest.raises(InjectedCrash, match="before CAS"):
        scenario.publisher(FakeVerifier(), fault_hook=stop_after_ready).integrate(
            candidate,
            integration_id=integration_id,
            operation_id=uuid4(),
        )

    record = observed["record"]
    assert record is not None
    assert record.state is IntegrationState.READY
    assert record.trial_sha == candidate.commit_sha
    assert observed["ref"] == scenario.initial_sha
    assert [event.event_type for event in observed["events"]] == [
        "integration_intent_created"
    ]
    task = scenario.store.get_task(persisted.task.id)
    assert task is not None
    assert task.status is TaskStatus.INTEGRATING


def test_reconcile_finalizes_crash_after_ref_publication_without_reverification(
    scenario: Scenario,
) -> None:
    candidate = scenario.build_candidate(
        "crash-after-ref", tracked_content=b"published before crash\n"
    )
    persisted = scenario.prepare(candidate)
    integration_id = uuid4()

    def crash_after_ref(boundary: str) -> None:
        if boundary == "after_ref_publication":
            raise InjectedCrash("after ref")

    with pytest.raises(InjectedCrash, match="after ref"):
        scenario.publisher(FakeVerifier(), fault_hook=crash_after_ref).integrate(
            candidate,
            integration_id=integration_id,
            operation_id=uuid4(),
        )

    assert scenario.manager.read_ref(INTEGRATION_REF) == candidate.commit_sha
    assert _record(scenario, integration_id).state is IntegrationState.READY
    recovery_verifier = FakeVerifier()
    result = scenario.publisher(recovery_verifier).reconcile(
        candidate, integration_id=integration_id
    )

    assert result.recovered is True
    assert result.published_sha == candidate.commit_sha
    assert recovery_verifier.calls == []
    assert _record(scenario, integration_id).state is IntegrationState.PUBLISHED
    task = scenario.store.get_task(persisted.task.id)
    assert task is not None
    assert task.status is TaskStatus.INTEGRATED


def test_reconcile_revalidates_and_replays_crash_after_ready(
    scenario: Scenario,
) -> None:
    candidate = scenario.build_candidate(
        "crash-after-ready", tracked_content=b"ready before crash\n"
    )
    scenario.prepare(candidate)
    integration_id = uuid4()

    def crash_after_ready(boundary: str) -> None:
        if boundary == "after_ready":
            raise InjectedCrash("after ready")

    with pytest.raises(InjectedCrash, match="after ready"):
        scenario.publisher(FakeVerifier(), fault_hook=crash_after_ready).integrate(
            candidate,
            integration_id=integration_id,
            operation_id=uuid4(),
        )

    assert scenario.manager.read_ref(INTEGRATION_REF) == scenario.initial_sha
    recovery_verifier = FakeVerifier()
    result = scenario.publisher(recovery_verifier).reconcile(
        candidate, integration_id=integration_id
    )

    assert result.recovered is True
    assert len(recovery_verifier.calls) == 1
    assert scenario.manager.read_ref(INTEGRATION_REF) == candidate.commit_sha
    assert _record(scenario, integration_id).state is IntegrationState.PUBLISHED


def test_reconcile_rejects_ref_matching_neither_durable_old_nor_trial(
    scenario: Scenario,
) -> None:
    candidate = scenario.build_candidate(
        "diverged-recovery", tracked_content=b"durable trial\n"
    )
    scenario.prepare(candidate)
    integration_id = uuid4()

    def crash_after_ready(boundary: str) -> None:
        if boundary == "after_ready":
            raise InjectedCrash("ready")

    with pytest.raises(InjectedCrash):
        scenario.publisher(FakeVerifier(), fault_hook=crash_after_ready).integrate(
            candidate,
            integration_id=integration_id,
            operation_id=uuid4(),
        )
    foreign = scenario.advance_integration(conflict=False)
    assert foreign not in {scenario.initial_sha, candidate.commit_sha}

    with pytest.raises(RepositoryDivergedError, match="neither"):
        scenario.publisher(FakeVerifier()).reconcile(
            candidate, integration_id=integration_id
        )

    assert scenario.manager.read_ref(INTEGRATION_REF) == foreign
    assert _record(scenario, integration_id).state is IntegrationState.READY


def test_two_ready_publications_racing_same_old_tip_have_exactly_one_winner(
    scenario: Scenario,
) -> None:
    first_candidate = scenario.build_candidate(
        "race-first", tracked_content=b"first racer\n"
    )
    second_candidate = scenario.build_candidate(
        "race-second", tracked_content=b"second racer\n"
    )
    scenario.persist_project()
    scenario.persist_candidate(first_candidate)
    scenario.persist_candidate(second_candidate)
    first_id = uuid4()
    second_id = uuid4()
    first_ready = threading.Event()
    release_first = threading.Event()
    outcome: dict[str, object] = {}

    def hold_first(boundary: str) -> None:
        if boundary == "after_ready":
            first_ready.set()
            if not release_first.wait(timeout=20):
                raise TimeoutError("test did not release first publisher")

    def run_first() -> None:
        try:
            outcome["result"] = scenario.publisher(
                FakeVerifier(), fault_hook=hold_first
            ).integrate(
                first_candidate,
                integration_id=first_id,
                operation_id=uuid4(),
            )
        except BaseException as exc:
            outcome["error"] = exc

    thread = threading.Thread(target=run_first, name="integration-race", daemon=True)
    thread.start()
    assert first_ready.wait(timeout=20), "first publisher did not reach READY"
    try:
        second_result = scenario.publisher(FakeVerifier()).integrate(
            second_candidate,
            integration_id=second_id,
            operation_id=uuid4(),
        )
    finally:
        release_first.set()
        thread.join(timeout=20)

    assert not thread.is_alive()
    assert second_result.published_sha == second_candidate.commit_sha
    assert "result" not in outcome
    assert isinstance(outcome.get("error"), RepositoryDivergedError)
    assert scenario.manager.read_ref(INTEGRATION_REF) == second_candidate.commit_sha
    assert _record(scenario, first_id).state is IntegrationState.READY
    assert _record(scenario, second_id).state is IntegrationState.PUBLISHED


def test_reconcile_never_infers_publication_without_durable_intent(
    scenario: Scenario,
) -> None:
    candidate = scenario.build_candidate(
        "no-intent", tracked_content=b"ref exists without intent\n"
    )
    scenario.prepare(candidate)
    scenario.manager.update_ref(
        INTEGRATION_REF,
        candidate.commit_sha,
        scenario.initial_sha,
        message="test: simulate external publication",
    )

    with pytest.raises(IntegrationVerificationError, match="no durable integration intent"):
        scenario.publisher(FakeVerifier()).reconcile(
            candidate, integration_id=uuid4()
        )

    assert scenario.manager.read_ref(INTEGRATION_REF) == candidate.commit_sha
    assert IntegrationStore(scenario.database).list_by_state(
        scenario.project_id, IntegrationState.PUBLISHED
    ) == ()
