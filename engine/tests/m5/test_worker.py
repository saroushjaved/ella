from __future__ import annotations

import asyncio
import hashlib
import inspect

import pytest

import localforge.agents.worker as worker_module
from localforge.agents import WorkerSession
from localforge.errors import (
    ActionValidationError,
    InferenceCancelledError,
    ProviderHealthError,
    ProviderTimeoutError,
    SandboxUnavailableError,
    WorkerLimitError,
)
from localforge.models import (
    AuditOutcome,
    CancellationToken,
    FinishReason,
    ProviderHealthStatus,
    ScriptedInferenceProvider,
    ScriptedResponse,
)

from .conftest import action_json, make_context


def test_isolated_check_outage_stops_worker_without_repair_loop(worker_fixture, monkeypatch):
    from localforge.tools.contracts import ToolResult

    async def unavailable(request, session):
        return ToolResult(call_id=request.call_id, ok=False,
                          error_class='sandbox_unavailable',
                          stderr='The isolated check could not run in Windows Sandbox.',
                          duration_ms=0)

    monkeypatch.setattr(worker_fixture['executor'], 'execute', unavailable)
    provider, worker = _worker(worker_fixture, (
        ScriptedResponse(action_json('tool', name='run_check', arguments={'command_id': 'pytest'})),
    ))
    with pytest.raises(SandboxUnavailableError, match='isolated worker check unavailable'):
        asyncio.run(worker.run(cancel=CancellationToken()))
    assert len(worker.audit_records) == 1
    assert len(provider.requests) == 1


def _worker(worker_fixture, steps, **overrides):
    provider = ScriptedInferenceProvider(steps)
    arguments = dict(
        provider=provider,
        broker=worker_fixture["executor"],
        tool_session=worker_fixture["session"],
        context=worker_fixture["context"],
        provider_name=provider.provider,
        model=provider.model,
        max_input_tokens=100_000,
        max_output_tokens=1024,
        max_turns=16,
        request_timeout_seconds=2,
    )
    arguments.update(overrides)
    return provider, WorkerSession(**arguments)


def test_identical_failed_tools_stop_before_spending_remaining_turns(worker_fixture):
    step = ScriptedResponse(action_json('tool', name='read_file', arguments={'path': 'missing.py'}))
    provider, worker = _worker(worker_fixture, (step,) * 16)
    with pytest.raises(WorkerLimitError, match='identical failed tool'):
        asyncio.run(worker.run(cancel=CancellationToken()))
    assert len(worker.audit_records) == 3
    assert all(not item.tool_result.ok for item in worker.audit_records)
    assert len(provider.requests) == 3


def test_distinct_failed_tool_arguments_do_not_share_failure_budget(worker_fixture):
    steps = tuple(ScriptedResponse(action_json('tool', name='read_file',
        arguments={'path': f'missing{index}.py'})) for index in range(4))
    steps += (ScriptedResponse(action_json('complete', summary='observed', changed_paths=[],
                                          requested_check_ids=[], risks=[])),)
    _, worker = _worker(worker_fixture, steps)
    assert asyncio.run(worker.run(cancel=CancellationToken())).completion.summary == 'observed'


def test_scripted_read_patch_check_and_completion_are_fenced_and_audited(
    worker_fixture,
) -> None:
    session = worker_fixture["session"]
    workspace = worker_fixture["workspace"]
    original = (workspace / "src" / "app.py").read_bytes()
    initial_source_hash = session.current_source_hash
    steps = (
        ScriptedResponse(
            action_json("tool", name="read_file", arguments={"path": "src/app.py"})
        ),
        ScriptedResponse(
            action_json(
                "tool",
                name="apply_patch",
                arguments={
                    "expected_source_hash": initial_source_hash,
                    "edits": [
                        {
                            "operation": "update",
                            "path": "src/app.py",
                            "preimage_sha256": hashlib.sha256(original).hexdigest(),
                            "content": "def value():\n    return 2\n",
                        }
                    ],
                },
            )
        ),
        ScriptedResponse(
            action_json("tool", name="run_check", arguments={"command_id": "pytest"})
        ),
        ScriptedResponse(
            action_json(
                "complete",
                summary="Updated value and requested the trusted unit check.",
                changed_paths=["src/app.py"],
                requested_check_ids=["pytest"],
                risks=[],
            )
        ),
    )
    provider, worker = _worker(worker_fixture, steps)

    result = asyncio.run(worker.run(cancel=CancellationToken()))

    assert result.completion.changed_paths == ("src/app.py",)
    assert result.final_source_hash == session.current_source_hash
    assert result.final_source_hash != initial_source_hash
    assert (workspace / "src" / "app.py").read_text(encoding="utf-8").endswith(
        "return 2\n"
    )
    assert len(result.turns) == 4
    assert all(turn.outcome is AuditOutcome.ACCEPTED for turn in result.turns)
    assert tuple(turn.action.action for turn in result.turns) == (
        "tool",
        "tool",
        "tool",
        "complete",
    )
    assert result.turns[0].tool_result.value["content"].startswith("def value")
    assert result.turns[1].tool_request.source_hash == initial_source_hash
    assert result.turns[2].request.source_hash == result.final_source_hash
    assert result.turns[2].tool_result.value["accepted"] is True
    assert len(worker_fixture["dispatcher"].requests) == 1
    assert len(provider.requests) == 4
    provider.assert_exhausted()


@pytest.mark.parametrize(
    "content",
    [
        "{",
        "[]",
        action_json("unknown", value=1),
        action_json("complete", summary="done", changed_paths=[], requested_check_ids=[], risks=[], extra=True),
        '{"schema_version":1,"action":"complete","action":"tool","summary":"x"}',
    ],
    ids=("malformed", "multiple", "unknown", "extra", "duplicate-key"),
)
def test_malformed_unknown_multiple_or_extra_actions_fail_closed(
    worker_fixture, content: str
) -> None:
    _, worker = _worker(worker_fixture, (ScriptedResponse(content),))

    with pytest.raises(ActionValidationError):
        asyncio.run(worker.run(cancel=CancellationToken()))

    assert len(worker.audit_records) == 1
    assert worker.audit_records[0].outcome is AuditOutcome.REJECTED
    assert worker.audit_records[0].response is not None
    assert worker.audit_records[0].action is None


def test_truncated_output_fails_before_action_execution(worker_fixture) -> None:
    _, worker = _worker(
        worker_fixture,
        (
            ScriptedResponse(
                action_json(
                    "tool", name="apply_patch", arguments={"unexpected": True}
                ),
                finish_reason=FinishReason.LENGTH,
            ),
        ),
    )
    before = (worker_fixture["workspace"] / "src" / "app.py").read_bytes()

    from localforge.errors import WorkerOutputLimitError

    with pytest.raises(WorkerOutputLimitError, match="truncated"):
        asyncio.run(worker.run(cancel=CancellationToken()))

    assert (worker_fixture["workspace"] / "src" / "app.py").read_bytes() == before
    assert worker.audit_records[0].outcome is AuditOutcome.REJECTED


def test_provider_timeout_is_audited(worker_fixture) -> None:
    _, worker = _worker(
        worker_fixture,
        (ScriptedResponse(action_json("complete", summary="late"), delay_seconds=1.0),),
        request_timeout_seconds=0.01,
    )

    with pytest.raises(ProviderTimeoutError):
        asyncio.run(worker.run(cancel=CancellationToken()))

    assert worker.audit_records[0].outcome is AuditOutcome.TIMEOUT
    assert worker.audit_records[0].response is None


def test_cancellation_fences_the_live_session(worker_fixture) -> None:
    provider, worker = _worker(
        worker_fixture,
        (ScriptedResponse(action_json("complete", summary="late"), delay_seconds=10.0),),
        request_timeout_seconds=30,
    )
    cancel = CancellationToken()

    async def scenario():
        task = asyncio.create_task(worker.run(cancel=cancel))
        for _ in range(100):
            if provider.requests:
                break
            await asyncio.sleep(0.001)
        cancel.cancel("attempt superseded")
        await task

    with pytest.raises(InferenceCancelledError, match="superseded"):
        asyncio.run(scenario())

    assert worker.audit_records[0].outcome is AuditOutcome.CANCELLED
    assert worker.audit_records[0].response is None


def test_context_and_history_overflow_fail_before_an_additional_model_call(
    worker_fixture,
) -> None:
    provider = ScriptedInferenceProvider(
        (ScriptedResponse(action_json("complete", summary="unused")),)
    )
    with pytest.raises(WorkerLimitError, match="context bundle"):
        WorkerSession(
            provider=provider,
            broker=worker_fixture["executor"],
            tool_session=worker_fixture["session"],
            context=make_context(estimated_tokens=101),
            provider_name=provider.provider,
            model=provider.model,
            max_input_tokens=100,
        )

    _, worker = _worker(
        worker_fixture,
        (ScriptedResponse(action_json("complete", summary="unused")),),
        max_input_tokens=1000,
    )
    with pytest.raises(WorkerLimitError, match="history"):
        asyncio.run(worker.run(cancel=CancellationToken()))
    assert not worker.provider.requests


def test_unhealthy_runtime_fails_before_generation(worker_fixture) -> None:
    provider = ScriptedInferenceProvider(
        (ScriptedResponse(action_json("complete", summary="unused")),),
        health_status=ProviderHealthStatus.UNHEALTHY,
    )
    worker = WorkerSession(
        provider=provider,
        broker=worker_fixture["executor"],
        tool_session=worker_fixture["session"],
        context=worker_fixture["context"],
        provider_name=provider.provider,
        model=provider.model,
        max_input_tokens=100_000,
    )

    with pytest.raises(ProviderHealthError):
        asyncio.run(worker.run(cancel=CancellationToken()))
    assert not provider.requests
    assert worker.audit_records == ()


def test_worker_module_has_no_direct_filesystem_process_or_network_primitive() -> None:
    source = inspect.getsource(worker_module)
    assert "subprocess" not in source
    assert "os." not in source
    assert "Path(" not in source
    assert ".open(" not in source
    assert "socket" not in source


def test_worker_history_can_cross_the_old_128_message_boundary(worker_fixture) -> None:
    steps = tuple(
        ScriptedResponse(
            action_json(
                "tool",
                name="list_directory",
                arguments={"path": "", "recursive": False, "max_entries": 10},
            )
        )
        for _ in range(64)
    ) + (ScriptedResponse(action_json("complete", summary="bounded completion")),)
    provider, worker = _worker(
        worker_fixture,
        steps,
        max_input_tokens=1_000_000,
        max_turns=65,
        max_repeated_no_progress_calls=65,
    )

    result = asyncio.run(worker.run(cancel=CancellationToken()))

    assert len(result.turns) == 65
    assert len(provider.requests[-1].messages) == 130
    provider.assert_exhausted()
