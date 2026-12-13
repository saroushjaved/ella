from __future__ import annotations

import asyncio

import pytest

from localforge.agents import Planner, Reviewer
from localforge.domain.execution import ReviewVerdict
from localforge.errors import ActionValidationError
from localforge.models import (
    AuditOutcome,
    CancellationToken,
    ScriptedInferenceProvider,
    ScriptedResponse,
)

from .conftest import OPERATION_ID, action_json


def test_reviewer_returns_a_source_bound_repair_decision(worker_fixture) -> None:
    provider = ScriptedInferenceProvider((
        ScriptedResponse(action_json(
            "review",
            verdict="repair",
            findings=[{
                "severity": "medium",
                "description": "Add an edge-case assertion.",
                "affected_paths": ["src/app.py"],
            }],
            confidence=0.85,
            recommended_repair_scope=["src/app.py"],
        )),
    ))
    reviewer = Reviewer(
        provider=provider,
        tool_session=worker_fixture["session"],
        context=worker_fixture["context"],
        provider_name=provider.provider,
        model=provider.model,
        max_input_tokens=100_000,
    )

    outcome = asyncio.run(reviewer.review(
        worker_summary="Updated the implementation.",
        verification=None,
        cancel=CancellationToken(),
    ))

    assert outcome.review.verdict is ReviewVerdict.REPAIR
    assert outcome.review.source_revision == worker_fixture["context"].source_revision
    assert outcome.review.recommended_repair_scope == ("src/app.py",)
    assert outcome.exchange.outcome is AuditOutcome.ACCEPTED
    assert outcome.exchange.request.source_hash == worker_fixture["session"].current_source_hash
    assert provider.remaining == 0


def test_reviewer_rejects_repair_scope_outside_task_scope(worker_fixture) -> None:
    provider = ScriptedInferenceProvider((
        ScriptedResponse(action_json(
            "review", verdict="repair",
            findings=[{"severity": "high", "description": "Change docs.", "affected_paths": ["docs/readme.md"]}],
            confidence=1.0,
            recommended_repair_scope=["docs"],
        )),
    ))
    reviewer = Reviewer(
        provider=provider,
        tool_session=worker_fixture["session"],
        context=worker_fixture["context"],
        provider_name=provider.provider,
        model=provider.model,
        max_input_tokens=100_000,
    )
    with pytest.raises(ActionValidationError, match="write scope"):
        asyncio.run(reviewer.review(
            worker_summary="No relevant edit.", verification=None,
            cancel=CancellationToken(),
        ))
    assert reviewer.audit_record is not None
    assert reviewer.audit_record.outcome is AuditOutcome.REJECTED


def test_planner_validates_dag_scopes_and_trusted_checks() -> None:
    provider = ScriptedInferenceProvider((
        ScriptedResponse(action_json(
            "plan",
            summary="Implement then verify.",
            tasks=[
                {"key": "implement", "title": "Implement", "description": "Change the source.", "dependency_keys": [], "write_scope": ["src"], "required_check_ids": ["pytest"], "priority": 2},
                {"key": "verify", "title": "Verify", "description": "Add focused tests.", "dependency_keys": ["implement"], "write_scope": ["tests"], "required_check_ids": ["pytest"], "priority": 1},
            ],
        )),
    ))
    planner = Planner(
        provider=provider,
        operation_id=OPERATION_ID,
        source_hash="c" * 64,
        provider_name=provider.provider,
        model=provider.model,
        allowed_check_ids=("pytest",),
        max_input_tokens=100_000,
    )

    outcome = asyncio.run(planner.plan(
        objective="Implement the approved change.",
        repository_summary={"language": "python", "files": 10},
        cancel=CancellationToken(),
    ))

    assert tuple(task.key for task in outcome.proposal.tasks) == ("implement", "verify")
    assert outcome.proposal.tasks[1].dependency_keys == ("implement",)
    assert len(outcome.proposal_hash) == 64
    assert outcome.exchange.outcome is AuditOutcome.ACCEPTED
    assert outcome.exchange.request.session_id is None
    assert outcome.exchange.request.attempt_id is None


@pytest.mark.parametrize(
    "write_scope,check_id,match",
    [
        (["../escape"], "pytest", "action schema"),
        (["src"], "shell-anything", "untrusted check"),
    ],
)
def test_planner_rejects_unsafe_or_untrusted_task_proposals(
    write_scope, check_id, match
) -> None:
    provider = ScriptedInferenceProvider((
        ScriptedResponse(action_json(
            "plan", summary="invalid",
            tasks=[{
                "key": "task", "title": "Task", "description": "Invalid task.",
                "dependency_keys": [], "write_scope": write_scope,
                "required_check_ids": [check_id],
            }],
        )),
    ))
    planner = Planner(
        provider=provider,
        operation_id=OPERATION_ID,
        source_hash="c" * 64,
        provider_name=provider.provider,
        model=provider.model,
        allowed_check_ids=("pytest",),
        max_input_tokens=100_000,
    )
    with pytest.raises(ActionValidationError, match=match):
        asyncio.run(planner.plan(
            objective="Reject unsafe work.", repository_summary={"files": 1},
            cancel=CancellationToken(),
        ))
    assert planner.audit_record is not None
    assert planner.audit_record.outcome is AuditOutcome.REJECTED

