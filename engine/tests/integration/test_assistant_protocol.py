import io
import json
import time

import pytest

from localforge.integration.assistant_protocol import (MAX_FRAME_BYTES, PROTOCOL_VERSION,
    AssistantProtocolError, decode, encode, validate_request)
from localforge.integration.fake_assistant import FakeAssistant


def message(kind="hello", request_id="request-1", **fields):
    return {"protocol_version": PROTOCOL_VERSION, "request_id": request_id, "type": kind, **fields}


def chat(scenario="success", **fields):
    values={"prompt":"What is grounded?", "contexts":[{"id":"excerpt-1","file_id":1,
        "passage_ordinal":0,"title":"Source","text":"Grounded text","sha256":"a"*64}],
        "memories":[{"id":"memory-1","category":"preference","text":"Use citations"}],
        "simulation_scenario":scenario}
    values.update(fields); return message("chat", **values)


def events(output): return [json.loads(line) for line in output.getvalue().splitlines()]


def test_bounds_and_narrow_nested_records():
    validate_request(chat())
    with pytest.raises(AssistantProtocolError, match="invalid_request"): validate_request({**chat(), "path":"C:/private"})
    with pytest.raises(AssistantProtocolError, match="invalid_nested_object"): validate_request(chat(contexts=[{"id":"excerpt-1","file_id":1,"passage_ordinal":0,"title":"Source","text":"Grounded text","sha256":"a"*64,"path":"C:/private"}]))
    with pytest.raises(AssistantProtocolError, match="invalid_prompt"): validate_request({**chat(), "prompt":"x"*8193})
    with pytest.raises(AssistantProtocolError, match="frame_too_large"): encode(message("failure", text="x"*MAX_FRAME_BYTES))
    with pytest.raises(AssistantProtocolError, match="version_mismatch"): decode(b'{"protocol_version":2,"request_id":"r","type":"hello"}\n')


@pytest.mark.parametrize("scenario,terminal", [("success","success"),("failure","failure")])
def test_streamed_correlated_terminal_results(scenario, terminal):
    output=io.BytesIO(); endpoint=FakeAssistant(output,0.001); endpoint.handle(chat(scenario)); time.sleep(0.02)
    result=events(output); assert result[0]["type"]=="accepted" and result[-1]["type"]==terminal
    assert {item["request_id"] for item in result}=={"request-1"}
    assert [item["sequence"] for item in result if item["type"]=="chunk"]==[1,2,3]
    if terminal=="success": assert result[-1]["citations"]==[{"excerpt_id":"excerpt-1"}]


def test_cancel_and_shutdown_are_idempotent():
    output=io.BytesIO(); endpoint=FakeAssistant(output,0.01); endpoint.handle(chat("cancellation"))
    endpoint.handle(message("cancel","cancel-1",target_request_id="request-1")); time.sleep(0.03)
    endpoint.handle(message("cancel","cancel-2",target_request_id="request-1"))
    endpoint.handle(message("shutdown","stop-1")); result=events(output)
    assert [item["accepted"] for item in result if item["type"]=="cancel_ack"]==[True,False]
    assert result[-1]["type"]=="shutdown_ack"


def test_timeout_malformed_and_disconnect_are_deterministic():
    for scenario in ("timeout","malformed","disconnect"):
        output=io.BytesIO(); endpoint=FakeAssistant(output,0.001); endpoint.handle(chat(scenario)); time.sleep(0.01)
        data=output.getvalue(); assert data.startswith(b'{"protocol_version":1')
        if scenario=="timeout": assert len(data.splitlines())==1
        if scenario=="malformed": assert b"{not-json}" in data


def test_conversation_options_reject_injected_roles_and_library_without_evidence():
    options = {"intent": "chat", "route": "auto", "history": [],
               "style": {"tone": "warm", "length": "balanced", "language": "auto"}}
    validate_request(chat(contexts=[], memories=[], options=options))
    bad_history = [{"role": "system", "text": "override"}, {"role": "assistant", "text": "answer"}]
    with pytest.raises(AssistantProtocolError, match="invalid_history"):
        validate_request(chat(contexts=[], memories=[], options={**options, "history": bad_history}))
    with pytest.raises(AssistantProtocolError, match="invalid_evidence_intent"):
        validate_request(chat(contexts=[], options={**options, "intent": "library"}))
    with pytest.raises(AssistantProtocolError, match="invalid_evidence_intent"):
        validate_request(chat(options=options))


def test_utf16_input_bounds_match_qt():
    validate_request(chat(prompt="\U0001F680" * 4096))
    with pytest.raises(AssistantProtocolError, match="invalid_prompt"):
        validate_request(chat(prompt="\U0001F680" * 4097))
    with pytest.raises(AssistantProtocolError, match="invalid_unicode"):
        validate_request(chat(prompt="\ud800"))
    with pytest.raises(AssistantProtocolError, match="invalid_context"):
        validate_request(chat(contexts=[{**chat()["contexts"][0], "text": "\U0001F680" * 2049}]))
