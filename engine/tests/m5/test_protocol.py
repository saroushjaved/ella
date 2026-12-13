from __future__ import annotations

import asyncio
from uuid import UUID

import pytest
from pydantic import ValidationError

from localforge.errors import ActionValidationError, InferenceCancelledError
from localforge.models import (
    CancellationToken,
    MessageRole,
    ModelMessage,
    ModelRequest,
    ModelRole,
    await_with_cancel,
    parse_plan_action,
    parse_review_action,
    parse_worker_action,
)

from .conftest import ATTEMPT_ID, OPERATION_ID, SESSION_ID, action_json


def _request(**overrides) -> ModelRequest:
    values = dict(
        call_id=UUID("60000000-0000-4000-8000-000000000006"),
        operation_id=OPERATION_ID,
        session_id=SESSION_ID,
        attempt_id=ATTEMPT_ID,
        role=ModelRole.WORKER,
        provider="test-provider",
        model="test-model",
        source_hash="a" * 64,
        context_hash="b" * 64,
        prompt_version="worker-v1",
        messages=(
            ModelMessage(role=MessageRole.SYSTEM, content="trusted policy"),
            ModelMessage(role=MessageRole.USER, content="framed context"),
        ),
        response_schema={"type": "object"},
        estimated_input_tokens=20,
        max_input_tokens=100,
        max_output_tokens=20,
        timeout_seconds=1.0,
    )
    values.update(overrides)
    return ModelRequest(**values)


def test_model_request_requires_bound_worker_identity_and_system_first() -> None:
    with pytest.raises(ValidationError, match="session and attempt"):
        _request(session_id=None)
    with pytest.raises(ValidationError, match="first model message"):
        _request(
            messages=(
                ModelMessage(role=MessageRole.USER, content="untrusted"),
                ModelMessage(role=MessageRole.USER, content="more"),
            )
        )
    with pytest.raises(ValidationError, match="estimated input"):
        _request(estimated_input_tokens=101)


def test_strict_action_parsers_accept_only_role_specific_single_actions() -> None:
    completion = parse_worker_action(action_json("complete", summary="done"))
    assert completion.action == "complete"

    review = parse_review_action(
        action_json(
            "review",
            verdict="repair",
            findings=[
                {
                    "severity": "high",
                    "description": "The value is wrong.",
                    "affected_paths": ["src/app.py"],
                }
            ],
            confidence=0.9,
            recommended_repair_scope=["src/app.py"],
        )
    )
    assert review.verdict.value == "repair"

    plan = parse_plan_action(
        action_json(
            "plan",
            summary="two ordered tasks",
            tasks=[
                {
                    "key": "first",
                    "title": "First",
                    "description": "Make the first change.",
                    "dependency_keys": [],
                    "write_scope": ["src"],
                    "required_check_ids": ["pytest"],
                },
                {
                    "key": "second",
                    "title": "Second",
                    "description": "Verify the dependent change.",
                    "dependency_keys": ["first"],
                    "write_scope": ["tests"],
                    "required_check_ids": ["pytest"],
                },
            ],
        )
    )
    assert plan.tasks[1].dependency_keys == ("first",)

    for invalid in (
        "{} {}",
        "[{}]",
        '{"schema_version":1,"action":"complete","action":"tool","summary":"x"}',
        action_json("review", verdict="pass", findings=[], confidence=1.0),
    ):
        with pytest.raises(ActionValidationError):
            parse_worker_action(invalid)


def test_plan_parser_rejects_unknown_dependency_and_cycle() -> None:
    unknown = action_json(
        "plan",
        summary="invalid",
        tasks=[{
            "key": "a", "title": "A", "description": "A task.",
            "dependency_keys": ["missing"], "write_scope": ["src"],
            "required_check_ids": ["pytest"],
        }],
    )
    cycle = action_json(
        "plan",
        summary="invalid",
        tasks=[
            {"key": "a", "title": "A", "description": "A task.", "dependency_keys": ["b"], "write_scope": ["src"], "required_check_ids": ["pytest"]},
            {"key": "b", "title": "B", "description": "B task.", "dependency_keys": ["a"], "write_scope": ["tests"], "required_check_ids": ["pytest"]},
        ],
    )
    for document in (unknown, cycle):
        with pytest.raises(ActionValidationError):
            parse_plan_action(document)


def test_cancellation_token_interrupts_a_pending_awaitable() -> None:
    cancel = CancellationToken()

    async def scenario() -> None:
        pending = await_with_cancel(
            asyncio.sleep(30), cancel=cancel, timeout_seconds=60
        )
        task = asyncio.create_task(pending)
        await asyncio.sleep(0)
        cancel.cancel("test stop")
        await task

    with pytest.raises(InferenceCancelledError, match="test stop"):
        asyncio.run(scenario())


def test_direct_task_cancellation_drains_and_types_the_inner_operation() -> None:
    cancelled = asyncio.Event()

    async def inner() -> None:
        try:
            await asyncio.sleep(30)
        finally:
            cancelled.set()

    async def scenario() -> None:
        task = asyncio.create_task(
            await_with_cancel(
                inner(), cancel=CancellationToken(), timeout_seconds=60
            )
        )
        await asyncio.sleep(0)
        task.cancel()
        await task

    with pytest.raises(InferenceCancelledError, match="task was cancelled"):
        asyncio.run(scenario())
    assert cancelled.is_set()
