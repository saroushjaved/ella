from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

from localforge.context.bundle import build_context_bundle
from localforge.domain.attempt import FailureClass
from localforge.domain.project import (
    Project,
    ProjectProfile,
    ProjectStatus,
    SupervisorPolicySnapshot,
)
from localforge.domain.supervisor import (
    EscalationPacket,
    EscalationTrigger,
    FailureSummary,
)
from localforge.domain.task import (
    AcceptanceCriterion,
    Task,
    TaskContract,
    TaskKind,
    TaskStatus,
    ValidationPolicy,
)
from localforge.persistence.sqlite import SQLiteStore
from localforge.persistence.store import StateStore
from localforge.supervisor.packets import PacketBuilder

NOW = datetime(2026, 9, 24, tzinfo=UTC)
SHA1 = "a" * 40
SHA256 = "b" * 64


@pytest.fixture
def project() -> Project:
    return Project(
        id=uuid4(), objective="Repair a blocked task", repository_path="D:/work/m9",
        profile=ProjectProfile.PYTHON_CLI, initial_sha=SHA1,
        integration_ref="refs/localforge/integration", integration_tip=SHA1,
        plan_version=1, architecture_hash=SHA256, policy_snapshot={"network": False},
        supervisor_policy=SupervisorPolicySnapshot(
            enabled=True, automatic=True, max_calls_per_project=6,
            max_input_tokens_per_call=20_000, max_output_tokens_per_call=3_000,
            max_project_cost_usd=3.0,
        ),
        status=ProjectStatus.READY, version=0, created_at=NOW, updated_at=NOW,
    )


@pytest.fixture
def task(project: Project) -> Task:
    return Task(
        id=uuid4(), project_id=project.id, kind=TaskKind.IMPLEMENTATION,
        description="Fix the failure", priority=1,
        contract=TaskContract(objective="Fix", expected_output="Passing tests"),
        acceptance_criteria=(AcceptanceCriterion(id="tests", description="Tests pass"),),
        write_scope=("src",),
        validation_policy=ValidationPolicy(required_command_ids=("pytest",)),
        base_sha=SHA1, status=TaskStatus.BLOCKED, version=0,
    )


@pytest.fixture
def state_store(tmp_path: Path, project: Project, task: Task) -> StateStore:
    database = SQLiteStore(tmp_path / "state")
    store = StateStore(database, clock=lambda: NOW)
    store.create_project(project)
    store.create_task(task)
    yield store
    database.close()


@pytest.fixture
def packet(project: Project, task: Task) -> EscalationPacket:
    context = build_context_bundle(
        source_revision=SHA1, selection_policy_version="m9-test",
        task_contract=task.contract, instruction_items=(), file_items=(), diff_items=(),
        test_items=(), previous_attempt_items=(), token_budget=2_000,
        estimated_tokens=100, omitted_item_hashes=(),
    )
    failures = (
        FailureSummary(
            failure_class=FailureClass.IMPLEMENTATION, fingerprint="1" * 64,
            summary="first local repair failed", bounded_output="first failure",
        ),
        FailureSummary(
            failure_class=FailureClass.VERIFICATION, fingerprint="2" * 64,
            summary="review repair failed", bounded_output="second failure",
        ),
    )
    return PacketBuilder().build(
        project_id=project.id, task_id=task.id,
        trigger=EscalationTrigger.REPEATED_DISTINCT_FAILURES,
        project_objective=project.objective, architecture_version=1,
        architecture_hash=project.architecture_hash, task_contract=task.contract,
        acceptance_criteria=task.acceptance_criteria, dependency_integrated_shas=(),
        source_tree_sha=SHA1, candidate_sha=None, affected_files=(),
        bounded_context=context, diff="diff --git a/a b/a\n", failures=failures,
        attempts=(), reviewer_diagnosis=None,
        question="What bounded repair should local execution try?",
    )
