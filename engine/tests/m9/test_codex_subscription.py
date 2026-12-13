from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import pytest

from localforge.config import SupervisorSettings
from localforge.domain.events import BillingState
from localforge.domain.supervisor import (
    EscalationTrigger,
    SupervisorDecision,
    SupervisorDecisionKind,
)
from localforge.errors import (
    BudgetExceededError,
    SupervisorPolicyError,
    SupervisorProtocolError,
    UnknownBillingOutcomeError,
)
from localforge.observability.events import EventAppender
from localforge.persistence.store import BudgetCaps
from localforge.supervisor._codex_diagnostics import CodexTransportFailure, FailureStage
from localforge.supervisor.budget import BudgetGovernor, UsageSettler
from localforge.supervisor.codex_subscription import (
    CodexExecResult,
    CodexExecTransport,
    CodexSubscriptionSupervisor,
)
from localforge.supervisor.pricing import price_snapshot_from_settings
from localforge.supervisor.protocol import SupervisorUsage


def test_real_transport_refuses_unqualified_tool_profile(monkeypatch):
    monkeypatch.setattr(
        "localforge.supervisor.codex_subscription.TOOL_ISOLATION_QUALIFIED", False,
    )
    transport = CodexExecTransport(run_root=Path("build/m9-guard-test"))
    with pytest.raises(SupervisorPolicyError, match="tool isolation is unqualified"):
        transport.send("packet", {}, model="gpt-6-astra", timeout_seconds=1)
    assert not Path("build/m9-guard-test").exists()


class FakeTransport:
    def __init__(self, response=None, *, error=None, availability_error=None):
        self.response = response
        self.error = error
        self.availability_error = availability_error
        self.calls = []

    def validate_available(self):
        if self.availability_error:
            raise self.availability_error

    def send(self, prompt, schema, *, model, timeout_seconds):
        self.calls.append((prompt, schema, model, timeout_seconds))
        if self.error:
            raise self.error
        return self.response


def service(state_store, transport, *, calls=6, events=None):
    settings = SupervisorSettings()
    price = price_snapshot_from_settings(settings)
    return CodexSubscriptionSupervisor(
        settings=settings,
        transport=transport,
        governor=BudgetGovernor(state_store, BudgetCaps(
            max_calls_per_project=calls,
            max_input_tokens_per_call=20_000,
            max_output_tokens_per_call=3_000,
            max_project_cost_microusd=3_000_000,
            max_global_cost_microusd_per_day=10_000_000,
        ), price),
        settler=UsageSettler(state_store, price),
        events=events,
    )


def response_for(packet, *, usage=None, changes=None):
    decision = SupervisorDecision(
        decision_id=uuid4(), packet_id=packet.packet_id,
        source_revision=packet.source_tree_sha,
        decision_kind=SupervisorDecisionKind.LOCAL_REPAIR,
        diagnosis="Try the bounded local repair", confidence=0.8,
        response_id="provider-value-is-not-authoritative",
    )
    output = decision.model_dump(mode="json", exclude={"response_id"})
    output.update(changes or {})
    return CodexExecResult(
        thread_id="subscription-thread-1", output_text=json.dumps(output),
        usage=usage or SupervisorUsage(input_tokens=1_000, cached_input_tokens=100, output_tokens=100),
    )


def test_subscription_call_settles_tokens_without_api_spend(state_store, project, packet):
    transport = FakeTransport(response_for(packet))
    result = service(state_store, transport).decide(project, packet, request_key="subscription")
    assert result.decision.decision_kind is SupervisorDecisionKind.LOCAL_REPAIR
    assert result.response_id == result.decision.response_id == "subscription-thread-1"
    prompt, schema, model, timeout = transport.calls[0]
    assert str(packet.packet_id) in prompt
    assert packet.source_tree_sha in prompt
    assert schema["additionalProperties"] is False
    assert schema["properties"]["packet_id"]["enum"] == [str(packet.packet_id)]
    assert schema["properties"]["source_revision"]["enum"] == [packet.source_tree_sha]
    assert (model, timeout) == ("gpt-6-astra", 600)
    call = state_store.get_model_call_by_request_key("subscription")
    assert call.billing_state is BillingState.SETTLED
    assert call.provider == "chatgpt"
    assert call.price_snapshot["service_tier"] == "plus"
    reservation = state_store.get_budget_reservation(call.reservation_id)
    assert call.reserved_cost_microusd == reservation.actual_cost_microusd == 0
    assert call.usage["input_tokens"] == 1_000
    assert call.usage["cached_input_tokens"] == 100
    assert len(transport.calls) == 1
    with pytest.raises(SupervisorPolicyError, match="already used"):
        service(state_store, transport).decide(project, packet, request_key="subscription")
    assert len(transport.calls) == 1


def test_subscription_policy_blocks_routine_unexhausted_and_opted_out_requests(
    state_store, project, packet,
):
    transport = FakeTransport(response_for(packet))
    supervisor = service(state_store, transport)
    final = packet.model_copy(update={"trigger": EscalationTrigger.FINAL_REVIEW})
    with pytest.raises(SupervisorPolicyError, match="final review"):
        supervisor.decide(project, final, request_key="final")
    repeated = packet.model_copy(update={"failures": (packet.failures[0], packet.failures[0])})
    with pytest.raises(SupervisorPolicyError, match="materially distinct"):
        supervisor.decide(project, repeated, request_key="repeated")
    opted_out = project.model_copy(update={
        "supervisor_policy": project.supervisor_policy.model_copy(update={"enabled": False}),
    })
    with pytest.raises(SupervisorPolicyError, match="opted in"):
        supervisor.decide(opted_out, packet, request_key="opted-out")
    assert transport.calls == []


def test_subscription_call_cap_blocks_even_with_zero_api_spend(state_store, project, packet):
    transport = FakeTransport(response_for(packet))
    events = EventAppender(state_store.database)
    with pytest.raises(BudgetExceededError, match="call cap exhausted"):
        service(state_store, transport, calls=0, events=events).decide(
            project, packet, request_key="no-allowance",
        )
    assert transport.calls == []
    recorded = events.list_project(project.id)
    assert len(recorded) == 1 and recorded[0].event_type == "budget_blocked"


def test_subscription_unavailable_does_not_reserve_or_send(state_store, project, packet):
    transport = FakeTransport(availability_error=SupervisorProtocolError("CLI missing"))
    with pytest.raises(SupervisorProtocolError, match="CLI missing"):
        service(state_store, transport).decide(project, packet, request_key="unavailable")
    assert state_store.get_model_call_by_request_key("unavailable") is None
    assert transport.calls == []


def test_subscription_unknown_request_is_not_replayed(state_store, project, packet):
    transport = FakeTransport(error=TimeoutError("outcome uncertain"))
    supervisor = service(state_store, transport)
    with pytest.raises(TimeoutError):
        supervisor.decide(project, packet, request_key="unknown")
    assert state_store.get_model_call_by_request_key("unknown").billing_state is BillingState.UNKNOWN
    with pytest.raises(UnknownBillingOutcomeError):
        supervisor.decide(project, packet, request_key="unknown")
    assert len(transport.calls) == 1


@pytest.mark.parametrize("typed", [True, False])
def test_failed_call_retains_private_diagnostics_and_unknown_fence(
    state_store, project, packet, typed,
):
    secret = "Bearer private-source-secret"
    error = CodexTransportFailure(
        "unresolved invocation", FailureStage.EXIT, returncode=17,
        stdout=secret.encode(), stderr=("unexpected argument " + secret).encode(),
    ) if typed else RuntimeError(secret)
    transport = FakeTransport(error=error)
    events = EventAppender(state_store.database)
    supervisor = service(state_store, transport, events=events)
    with pytest.raises(type(error)):
        supervisor.decide(project, packet, request_key="failed-private-call")
    call = state_store.get_model_call_by_request_key("failed-private-call")
    assert call.billing_state is BillingState.UNKNOWN
    assert call.provider_response_id is None and call.usage is None
    recorded = events.list_project(project.id)
    assert len(recorded) == 1
    event = recorded[0]
    assert event.event_type == "supervisor_transport_failed" and event.redacted
    assert event.payload["model_call_id"] == str(call.id)
    assert event.payload["packet_id"] == str(packet.packet_id)
    evidence = event.payload["diagnostics"]
    assert evidence["stage"] == ("process_exit" if typed else "unexpected_exception")
    assert evidence["hint"] == ("cli_argument_rejected" if typed else "unclassified")
    assert secret not in json.dumps(event.payload)
    for key in ("failed-private-call", "different-request-key"):
        with pytest.raises(UnknownBillingOutcomeError):
            supervisor.decide(project, packet, request_key=key)
    assert len(transport.calls) == 1


def test_diagnostic_persistence_failure_does_not_hide_failure_or_release_reservation(
    state_store, project, packet,
):
    class FailedEvents:
        def append(self, event):
            raise OSError("private disk error")

    error = TimeoutError("original failure")
    transport = FakeTransport(error=error)
    supervisor = service(state_store, transport, events=FailedEvents())
    with pytest.raises(TimeoutError) as caught:
        supervisor.decide(project, packet, request_key="event-write-failed")
    assert caught.value is error
    assert "private disk error" not in str(error.__notes__)
    assert state_store.get_model_call_by_request_key("event-write-failed").billing_state is BillingState.UNKNOWN
    with pytest.raises(UnknownBillingOutcomeError):
        supervisor.decide(project, packet, request_key="after-event-write-failed")
    assert len(transport.calls) == 1


@pytest.mark.parametrize("usage", [
    SupervisorUsage(input_tokens=30_000, output_tokens=1),
    SupervisorUsage(input_tokens=1, output_tokens=3_001),
])
def test_subscription_token_overrun_blocks_subsequent_project_calls(
    state_store, project, packet, usage,
):
    transport = FakeTransport(response_for(packet, usage=usage))
    supervisor = service(state_store, transport)
    with pytest.raises(UnknownBillingOutcomeError):
        supervisor.decide(project, packet, request_key="overrun")
    call = state_store.get_model_call_by_request_key("overrun")
    assert call.billing_state is BillingState.UNKNOWN
    assert call.usage["input_tokens"] == usage.input_tokens
    assert call.usage["output_tokens"] == usage.output_tokens
    with pytest.raises(UnknownBillingOutcomeError):
        supervisor.decide(project, packet, request_key="after-overrun")
    assert state_store.get_model_call_by_request_key("after-overrun") is None
    assert len(transport.calls) == 1


@pytest.mark.parametrize("changes", [
    {"packet_id": str(uuid4())},
    {"source_revision": "c" * 40},
    {"confidence": "0.8"},
    {"unexpected_field": "reject me"},
])
def test_subscription_rejects_invalid_or_wrong_request_decisions(
    state_store, project, packet, changes,
):
    transport = FakeTransport(response_for(packet, changes=changes))
    with pytest.raises(SupervisorProtocolError):
        service(state_store, transport).decide(project, packet, request_key="invalid-decision")
    call = state_store.get_model_call_by_request_key("invalid-decision")
    assert call.billing_state is BillingState.SETTLED
    assert call.provider_response_id == "subscription-thread-1"
    assert call.usage["input_tokens"] == 1000
    assert call.usage["output_tokens"] == 100
    with pytest.raises(SupervisorPolicyError, match="already used"):
        service(state_store, transport).decide(project, packet, request_key="invalid-decision")
    assert len(transport.calls) == 1


def test_rejected_decision_does_not_discard_receipt_or_free_call_allowance(state_store, project, packet):
    transport = FakeTransport(response_for(packet, changes={"decision_id": "not-a-uuid"}))
    supervisor = service(state_store, transport, calls=2, events=EventAppender(state_store.database))
    with pytest.raises(SupervisorProtocolError):
        supervisor.decide(project, packet, request_key="rejected")
    transport.response = response_for(packet)
    assert supervisor.decide(project, packet, request_key="different-call").decision.packet_id == packet.packet_id
    with pytest.raises(BudgetExceededError):
        supervisor.decide(project, packet, request_key="over-cap")
    assert len(transport.calls) == 2


def test_subscription_rejects_unmeasured_receipt_without_claiming_settlement(state_store, project, packet):
    response = response_for(packet)
    response = CodexExecResult("", response.output_text, response.usage)
    with pytest.raises(SupervisorProtocolError):
        service(state_store, FakeTransport(response)).decide(project, packet, request_key="no-receipt-id")
    assert state_store.get_model_call_by_request_key("no-receipt-id").billing_state is BillingState.UNKNOWN


def events_for(*, usage=None):
    return [
        {"type": "thread.started", "thread_id": "subscription-thread-1"},
        {"type": "turn.started"},
        {"type": "item.completed", "item": {"type": "agent_message", "text": "{}"}},
        {"type": "turn.completed", "usage": usage if usage is not None else {
            "input_tokens": 100, "cached_input_tokens": 20, "output_tokens": 30,
        }},
    ]


def parse_events(events):
    return CodexExecTransport._parse_events("\n".join(json.dumps(event) for event in events), "{}")


def test_subscription_jsonl_accepts_one_completed_text_turn():
    result = parse_events(events_for())
    assert result.thread_id == "subscription-thread-1"
    assert result.output_text == "{}"
    assert result.usage.ordinary_input_tokens == 80
    assert result.usage.output_tokens == 30


def test_subscription_jsonl_preserves_cache_write_usage():
    result = parse_events(events_for(usage={
        "input_tokens":100,"cached_input_tokens":20,"cache_write_input_tokens":30,"output_tokens":5,
    }))
    assert result.usage.cache_write_tokens == 30 and result.usage.ordinary_input_tokens == 50


@pytest.mark.parametrize("missing_index", [0, 3])
def test_subscription_jsonl_requires_thread_and_completion(missing_index):
    events = events_for()
    events.pop(missing_index)
    with pytest.raises(SupervisorProtocolError):
        parse_events(events)


@pytest.mark.parametrize("stdout", ["not-json", "[]", "null", "3"])
def test_subscription_jsonl_rejects_malformed_events(stdout):
    with pytest.raises(SupervisorProtocolError):
        CodexExecTransport._parse_events(stdout, "{}")


@pytest.mark.parametrize("extra", [
    {"type": "thread.started", "thread_id": "other-thread"},
    {"type": "turn.started"},
    {"type": "turn.completed", "usage": {"input_tokens": 1, "output_tokens": 1}},
    {"type": "error", "message": "failed"},
    {"type": "turn.failed", "error": {"message": "failed"}},
])
def test_subscription_jsonl_rejects_duplicate_turns_and_errors(extra):
    with pytest.raises(SupervisorProtocolError):
        parse_events(events_for() + [extra])


@pytest.mark.parametrize("usage", [
    {}, {"input_tokens": 1}, {"output_tokens": 1},
    {"input_tokens": -1, "output_tokens": 1},
    {"input_tokens": True, "output_tokens": 1},
    {"input_tokens": "100", "output_tokens": 1},
    {"input_tokens": 100, "output_tokens": 0.5},
    {"input_tokens": 100, "cached_input_tokens": 101, "output_tokens": 1},
])
def test_subscription_jsonl_requires_valid_usage(usage):
    with pytest.raises(SupervisorProtocolError):
        parse_events(events_for(usage=usage))


@pytest.mark.parametrize("tool_type", [
    "command_execution", "file_change", "mcp_tool_call", "web_search", "collab_tool_call",
])
def test_subscription_jsonl_rejects_tool_events(tool_type):
    events = events_for()
    events.insert(2, {"type": "item.started", "item": {"type": tool_type, "id": "tool-1"}})
    with pytest.raises(SupervisorProtocolError):
        parse_events(events)
