from __future__ import annotations

from localforge.context.budget import estimate_json_tokens
from localforge.domain.supervisor import EscalationTrigger
from localforge.supervisor.packets import PacketBuilder


def test_packet_redacts_secrets_and_truncates_with_hashes(packet, project, task) -> None:
    rebuilt = PacketBuilder(max_input_tokens=8_000, envelope_reserve_tokens=1_000).build(
        project_id=project.id, task_id=task.id,
        trigger=EscalationTrigger.ARCHITECTURE_CONTRADICTION,
        project_objective="token=super-secret-value", architecture_version=1,
        architecture_hash=project.architecture_hash, task_contract=task.contract,
        acceptance_criteria=task.acceptance_criteria, dependency_integrated_shas=(),
        source_tree_sha=packet.source_tree_sha, candidate_sha=None, affected_files=(),
        bounded_context=packet.bounded_context, diff="x" * 100_000,
        failures=packet.failures, attempts=(), reviewer_diagnosis=None,
        question="Use sk-abcdefghijklmnopqrstuvwxyz123456 safely",
    )
    rendered = rebuilt.model_dump_json()
    assert "super-secret-value" not in rendered
    assert "sk-abcdefghijklmnopqrstuvwxyz123456" not in rendered
    assert rebuilt.redaction.applied
    assert rebuilt.redaction.truncated
    assert rebuilt.redaction.omitted_hashes
    assert len(rebuilt.diff.encode()) <= 60 * 1024
    assert estimate_json_tokens(rebuilt.model_dump(mode="json")) <= 7_000


def test_packet_hash_and_truncation_are_repeatable(packet, project, task) -> None:
    fixed_id = packet.packet_id
    kwargs = {
        "project_id": project.id, "task_id": task.id, "trigger": packet.trigger,
        "project_objective": project.objective, "architecture_version": 1,
        "architecture_hash": project.architecture_hash, "task_contract": task.contract,
        "acceptance_criteria": task.acceptance_criteria, "dependency_integrated_shas": (),
        "source_tree_sha": packet.source_tree_sha, "candidate_sha": None,
        "affected_files": (), "bounded_context": packet.bounded_context,
        "diff": "d" * 70_000, "failures": packet.failures, "attempts": (),
        "reviewer_diagnosis": None, "question": "Why?",
    }
    first = PacketBuilder(new_uuid=lambda: fixed_id).build(**kwargs)
    second = PacketBuilder(new_uuid=lambda: fixed_id).build(**kwargs)
    assert first == second
