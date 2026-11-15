from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from localforge.domain.attempt import (
    Attempt,
    FailureClass,
    AttemptKind,
    AttemptStatus,
    validate_attempt_transition,
)
from localforge.domain.execution import (
    CommandResult,
    ContextBundle,
    InstructionItem,
    VerificationResult,
    VerificationStatus,
)
from localforge.domain.project import ProjectStatus, validate_project_transition
from localforge.domain.supervisor import (
    AddDependencyOperation,
    EscalationFile,
    EscalationPacket,
    EscalationTrigger,
    RedactionMetadata,
    SupervisorDecision,
    SupervisorDecisionKind,
)
from localforge.domain.task import (
    AcceptanceCriterion,
    Task,
    TaskContract,
    TaskKind,
    TaskStatus,
    ValidationPolicy,
    validate_task_transition,
)
from localforge.errors import InvalidTransitionError
from localforge.serialization import canonical_json_bytes, parse_json_model

SHA1 = "1" * 40
SHA256 = "2" * 64
NOW = datetime(2026, 9, 16, tzinfo=timezone.utc)


def contract() -> TaskContract:
    return TaskContract(objective="Implement one bounded task", expected_output="A verified patch")


def criterion() -> AcceptanceCriterion:
    return AcceptanceCriterion(id="tests", description="Required tests pass")


def context_bundle(*, estimated_tokens: int = 8, token_budget: int = 2816) -> ContextBundle:
    return ContextBundle(
        bundle_id=uuid4(),
        source_revision=SHA1,
        selection_policy_version="v1",
        task_contract=contract(),
        instruction_items=(
            InstructionItem(
                source="AGENTS.md",
                content="Keep changes bounded.",
                sha256=SHA256,
                priority=0,
                token_estimate=8,
            ),
        ),
        token_budget=token_budget,
        estimated_tokens=estimated_tokens,
        truncated=False,
        bundle_hash="3" * 64,
    )


def test_transition_tables_allow_only_approved_edges() -> None:
    validate_project_transition(ProjectStatus.DRAFT, ProjectStatus.READY)
    validate_task_transition(TaskStatus.ACTIVE, TaskStatus.CANDIDATE)
    validate_attempt_transition(AttemptStatus.RUNNING, AttemptStatus.VERIFYING)

    with pytest.raises(InvalidTransitionError):
        validate_project_transition(ProjectStatus.SUCCEEDED, ProjectStatus.RUNNING)
    with pytest.raises(InvalidTransitionError):
        validate_task_transition(TaskStatus.PENDING, TaskStatus.INTEGRATED)
    with pytest.raises(InvalidTransitionError):
        validate_attempt_transition(AttemptStatus.FAILED, AttemptStatus.RUNNING)


def test_task_state_invariants_and_malformed_ids_fail_closed() -> None:
    base = dict(
        id=uuid4(),
        project_id=uuid4(),
        kind=TaskKind.IMPLEMENTATION,
        description="Implement schemas",
        priority=10,
        contract=contract(),
        acceptance_criteria=(criterion(),),
        write_scope=("src/localforge",),
        validation_policy=ValidationPolicy(required_command_ids=("unit",)),
        base_sha=SHA1,
        version=0,
    )
    with pytest.raises(ValidationError, match="active_attempt_id"):
        Task(**base, status=TaskStatus.ACTIVE)
    with pytest.raises(ValidationError, match="candidate_sha"):
        Task(**base, status=TaskStatus.CANDIDATE)
    with pytest.raises(ValidationError, match="integrated_sha"):
        Task(**base, status=TaskStatus.INTEGRATED)
    with pytest.raises(ValidationError):
        Task(**{**base, "id": UUID(int=0)}, status=TaskStatus.PENDING)
    with pytest.raises(ValidationError):
        Task(**base, status="invented")


def test_attempt_requires_terminal_evidence_and_utc_timestamps() -> None:
    base = dict(
        id=uuid4(),
        task_id=uuid4(),
        ordinal=1,
        kind=AttemptKind.INITIAL,
        base_sha=SHA1,
        input_manifest_hash=SHA256,
        workspace_path="D:/state/worktrees/one",
        session_id=uuid4(),
        created_at=NOW,
        started_at=NOW,
    )
    with pytest.raises(ValidationError, match="finished_at"):
        Attempt(
            **base,
            status=AttemptStatus.FAILED,
            failure_class=FailureClass.VERIFICATION,
            failure_fingerprint=SHA256,
        )
    with pytest.raises(ValidationError, match="failure class"):
        Attempt(**base, status=AttemptStatus.FAILED, finished_at=NOW)
    with pytest.raises(ValidationError, match="UTC"):
        Attempt(**{**base, "created_at": NOW.replace(tzinfo=None)}, status=AttemptStatus.RUNNING)


def test_context_discriminator_budget_and_round_trip() -> None:
    bundle = context_bundle()
    assert parse_json_model(canonical_json_bytes(bundle), ContextBundle) == bundle

    raw = bundle.model_dump()
    raw["instruction_items"][0]["kind"] = "unknown"
    with pytest.raises(ValidationError, match="literal_error"):
        ContextBundle.model_validate(raw)
    with pytest.raises(ValidationError, match="exceeds token_budget"):
        ContextBundle(**{**bundle.model_dump(), "estimated_tokens": 2817})


def test_verification_pass_requires_all_required_commands_to_pass() -> None:
    command = CommandResult(
        command_id="pytest",
        status=VerificationStatus.FAIL,
        required=True,
        exit_code=1,
        duration_ms=25,
    )
    with pytest.raises(ValidationError, match="required command"):
        VerificationResult(
            run_id=uuid4(),
            attempt_id=uuid4(),
            source_tree_sha=SHA1,
            policy_hash=SHA256,
            environment_image_hash="4" * 64,
            commands=(command,),
            status=VerificationStatus.PASS,
            started_at=NOW,
            finished_at=NOW + timedelta(seconds=1),
        )


def test_supervisor_replan_operations_are_typed_and_bounded() -> None:
    task_id = uuid4()
    operation = AddDependencyOperation(
        task_id=task_id,
        prerequisite_task_id=uuid4(),
    )
    decision = SupervisorDecision(
        decision_id=uuid4(),
        packet_id=uuid4(),
        source_revision=SHA1,
        decision_kind=SupervisorDecisionKind.REPLAN,
        diagnosis="A dependency is missing",
        allowed_task_ids=(task_id,),
        proposed_replan_operations=(operation,),
        confidence=0.75,
        response_id="mock-response",
    )
    assert parse_json_model(canonical_json_bytes(decision), SupervisorDecision) == decision

    with pytest.raises(ValidationError, match="only a replan"):
        SupervisorDecision(**{**decision.model_dump(), "decision_kind": SupervisorDecisionKind.NO_CHANGE})
    unknown_operation = decision.model_dump()
    unknown_operation["proposed_replan_operations"][0]["kind"] = "run_command"
    with pytest.raises(ValidationError, match="union_tag_invalid"):
        SupervisorDecision.model_validate(unknown_operation)


def test_escalation_packet_round_trip_and_byte_limits() -> None:
    packet = EscalationPacket(
        packet_id=uuid4(),
        project_id=uuid4(),
        task_id=uuid4(),
        trigger=EscalationTrigger.REPEATED_DISTINCT_FAILURES,
        project_objective="Complete the approved task",
        architecture_version=1,
        architecture_hash=SHA256,
        task_contract=contract(),
        acceptance_criteria=(criterion(),),
        source_tree_sha=SHA1,
        affected_files=(
            EscalationFile(path="src/app.py", sha256=SHA256, content="print('safe')\n"),
        ),
        bounded_context=context_bundle(),
        diff="diff --git a/src/app.py b/src/app.py\n",
        question="Which approved repair should the conductor attempt?",
        redaction=RedactionMetadata(
            applied=False,
            rule_version="v1",
            redacted_item_count=0,
            truncated=False,
        ),
        packet_hash="5" * 64,
    )
    assert parse_json_model(canonical_json_bytes(packet), EscalationPacket) == packet

    with pytest.raises(ValidationError, match="60 KiB"):
        EscalationPacket(**{**packet.model_dump(), "diff": "é" * (31 * 1024)})
    with pytest.raises(ValidationError, match="16 KiB"):
        EscalationFile(path="src/app.py", sha256=SHA256, content="é" * 9000)
    with pytest.raises(ValidationError, match="20,000"):
        EscalationPacket(
            **{
                **packet.model_dump(),
                "bounded_context": context_bundle(estimated_tokens=20_001, token_budget=20_001),
            }
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("description", "x" * 16_385),
        ("write_scope", ("../escape",)),
        ("base_sha", "not-a-sha"),
    ],
)
def test_oversized_or_malformed_task_fields_fail_closed(field: str, value: object) -> None:
    data = dict(
        id=uuid4(),
        project_id=uuid4(),
        kind=TaskKind.IMPLEMENTATION,
        description="Implement schemas",
        priority=1,
        contract=contract(),
        acceptance_criteria=(criterion(),),
        write_scope=("src",),
        validation_policy=ValidationPolicy(required_command_ids=("unit",)),
        base_sha=SHA1,
        status=TaskStatus.PENDING,
        version=0,
    )
    data[field] = value
    with pytest.raises(ValidationError):
        Task(**data)
