from __future__ import annotations

import json
from uuid import uuid4

import pytest

from localforge.config import SupervisorSettings
from localforge.domain.events import BillingState
from localforge.domain.project import SupervisorPolicySnapshot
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


@pytest.mark.parametrize("bad_output", ["not-json", "{}", '{"packet_id":"wrong"}'])
def test_invalid_advice_keeps_verified_response_accounting(state_store, project, packet, bad_output):
    response = response_for(packet)
    response['output'][0]['content'][0]['text'] = bad_output
    transport = FakeTransport(response)
    supervisor = service(state_store, transport)
    with pytest.raises(SupervisorProtocolError):
        supervisor.decide(project, packet, request_key="invalid-advice")
    call = state_store.get_model_call_by_request_key("invalid-advice")
    assert call.billing_state is BillingState.SETTLED
    assert call.provider_response_id == response['id']
    assert call.usage['input_tokens'] == 1000 and call.usage['output_tokens'] == 100
    with pytest.raises(SupervisorPolicyError, match="already used"):
        supervisor.decide(project, packet, request_key="invalid-advice")
    assert len(transport.calls) == 1
from localforge.observability.events import EventAppender
from localforge.persistence.store import BudgetCaps
from localforge.supervisor.budget import BudgetGovernor, UsageSettler
from localforge.supervisor.openai_responses import (
    OpenAISupervisor,
    _strict_decision_schema,
)
from localforge.supervisor.pricing import standard_astra_price_snapshot


class FakeTransport:
    def __init__(self, response=None, error: Exception | None = None) -> None:
        self.response = response
        self.error = error
        self.calls = []

    def send(self, body, *, timeout_seconds):
        self.calls.append((body, timeout_seconds))
        if self.error:
            raise self.error
        return self.response


def service(state_store, transport, *, calls: int = 6, events=None) -> OpenAISupervisor:
    price = standard_astra_price_snapshot()
    caps = BudgetCaps(
        max_calls_per_project=calls, max_input_tokens_per_call=20_000,
        max_output_tokens_per_call=3_000, max_project_cost_microusd=3_000_000,
        max_global_cost_microusd_per_day=10_000_000,
    )
    return OpenAISupervisor(
        settings=SupervisorSettings(provider="responses"), transport=transport,
        governor=BudgetGovernor(state_store, caps, price),
        settler=UsageSettler(state_store, price),
        events=events,
    )


def response_for(packet):
    response_id = "resp_mock_1"
    decision = SupervisorDecision(
        decision_id=uuid4(), packet_id=packet.packet_id,
        source_revision=packet.source_tree_sha,
        decision_kind=SupervisorDecisionKind.LOCAL_REPAIR,
        diagnosis="Try the bounded local repair", confidence=0.8,
        response_id=response_id,
    )
    output = decision.model_dump(mode="json", exclude={"response_id"})
    return {
        "id": response_id,
        "output": [{"type": "message", "content": [
            {"type": "output_text", "text": json.dumps(output)}
        ]}],
        "usage": {
            "input_tokens": 1_000,
            "input_tokens_details": {"cached_tokens": 100, "cache_write_tokens": 200},
            "output_tokens": 100,
        },
    }


def test_mocked_responses_call_is_structured_private_and_settled(
    state_store, project, packet
) -> None:
    transport = FakeTransport(response_for(packet))
    result = service(state_store, transport).decide(project, packet, request_key="one")
    assert result.decision.decision_kind is SupervisorDecisionKind.LOCAL_REPAIR
    assert len(transport.calls) == 1
    body, timeout = transport.calls[0]
    assert timeout == 600
    assert body["store"] is False
    assert body["text"]["format"]["strict"] is True
    schema = body["text"]["format"]["schema"]
    assert schema["properties"]["packet_id"]["enum"] == [str(packet.packet_id)]
    assert schema["properties"]["source_revision"]["enum"] == [packet.source_tree_sha]
    assert body["max_output_tokens"] == 3_000
    call = state_store.get_model_call_by_request_key("one")
    assert call is not None and call.billing_state is BillingState.SETTLED
    assert call.usage["cache_write_tokens"] == 200


def test_response_schema_uses_only_supported_strict_subset() -> None:
    rendered = json.dumps(_strict_decision_schema())
    for unsupported in (
        '"default"', '"discriminator"', '"oneOf"', '"format": "uuid4"',
        '"maxItems"', '"maxLength"', '"minItems"', '"minLength"',
    ):
        assert unsupported not in rendered


def test_routine_or_unexhausted_policy_never_calls_provider(
    state_store, project, packet
) -> None:
    transport = FakeTransport(response_for(packet))
    final_packet = packet.model_copy(update={"trigger": EscalationTrigger.FINAL_REVIEW})
    with pytest.raises(SupervisorPolicyError, match="final review"):
        service(state_store, transport).decide(project, final_packet, request_key="routine")
    repeated = packet.model_copy(update={"failures": (packet.failures[0], packet.failures[0])})
    with pytest.raises(SupervisorPolicyError, match="materially distinct"):
        service(state_store, transport).decide(project, repeated, request_key="same-failure")
    opted_out = project.model_copy(update={
        "supervisor_policy": SupervisorPolicySnapshot(
            enabled=False, automatic=True, max_calls_per_project=6,
            max_input_tokens_per_call=20_000, max_output_tokens_per_call=3_000,
            max_project_cost_usd=3.0,
        )
    })
    with pytest.raises(SupervisorPolicyError, match="opted in"):
        service(state_store, transport).decide(opted_out, packet, request_key="opt-out")
    assert transport.calls == []


def test_cap_exhaustion_emits_budget_blocked_without_provider_call(
    state_store, project, packet
) -> None:
    transport = FakeTransport(response_for(packet))
    events = EventAppender(state_store.database)
    with pytest.raises(BudgetExceededError, match="call cap exhausted"):
        service(state_store, transport, calls=0, events=events).decide(
            project, packet, request_key="blocked"
        )
    assert transport.calls == []
    recorded = events.list_project(project.id)
    assert len(recorded) == 1 and recorded[0].event_type == "budget_blocked"


def test_unknown_request_is_never_automatically_replayed(
    state_store, project, packet
) -> None:
    transport = FakeTransport(error=TimeoutError("uncertain after send"))
    supervisor = service(state_store, transport)
    with pytest.raises(TimeoutError):
        supervisor.decide(project, packet, request_key="unknown")
    call = state_store.get_model_call_by_request_key("unknown")
    assert call is not None and call.billing_state is BillingState.UNKNOWN
    with pytest.raises(UnknownBillingOutcomeError):
        supervisor.decide(project, packet, request_key="unknown")
    assert len(transport.calls) == 1


@pytest.mark.parametrize('usage', [None, {}, {'input_tokens':True,'output_tokens':1},
    {'input_tokens':1000,'output_tokens':3001}])
def test_incomplete_or_over_cap_receipt_stays_fenced(state_store, project, packet, usage):
    response = response_for(packet)
    response['usage'] = usage
    transport = FakeTransport(response)
    supervisor = service(state_store, transport)
    with pytest.raises((SupervisorProtocolError,UnknownBillingOutcomeError)):
        supervisor.decide(project,packet,request_key='bad-usage')
    call = state_store.get_model_call_by_request_key('bad-usage')
    assert call.billing_state is BillingState.UNKNOWN
    with pytest.raises(UnknownBillingOutcomeError):
        supervisor.decide(project, packet, request_key="bad-usage")
    assert len(transport.calls) == 1
