import io
import json
import time

import pytest

from localforge.integration.fake_engine import FakeEngine
from localforge.integration.protocol import MAX_FRAME_BYTES, PROTOCOL_VERSION, ProtocolError, decode, encode, validate_request

def msg(kind="hello", rid="r-1", **values):
    return {"protocol_version": PROTOCOL_VERSION, "request_id": rid, "type": kind, **values}

def lines(output): return [json.loads(line) for line in output.getvalue().splitlines()]

def test_protocol_validation_and_version_mismatch():
    assert decode(encode(msg()))["type"] == "hello"
    with pytest.raises(ProtocolError, match="version_mismatch"): decode(b'{"protocol_version":2,"request_id":"r","type":"hello"}\n')
    with pytest.raises(ProtocolError, match="frame_too_large"): encode(msg("failure", text="x" * MAX_FRAME_BYTES))
    with pytest.raises(ProtocolError, match="malformed_json"): decode(b"{bad}\n")

def test_start_payload_is_narrow_and_bounded():
    validate_request(msg("start", task="hello", scenario="success"))
    with pytest.raises(ProtocolError): validate_request(msg("start", task="hello", scenario="success", command="dir"))
    with pytest.raises(ProtocolError): validate_request(msg("start", task="x" * 4097, scenario="success"))

@pytest.mark.parametrize("scenario,terminal", [("success", "success"), ("failure", "failure")])
def test_correlated_ordered_terminal_results(scenario, terminal):
    output = io.BytesIO(); engine = FakeEngine(output, 0.001)
    engine.handle(msg("start", rid="task-1", task="demo", scenario=scenario)); time.sleep(0.02)
    events = lines(output); assert [e["type"] for e in events][0] == "accepted"; assert events[-1]["type"] == terminal
    assert {e["request_id"] for e in events} == {"task-1"}
    assert [e["sequence"] for e in events if e["type"] == "progress"] == [1, 2, 3]

def test_cancellation_race_and_repeated_cancel():
    output = io.BytesIO(); engine = FakeEngine(output, 0.01)
    engine.handle(msg("start", rid="task-1", task="demo", scenario="cancellation"))
    engine.handle(msg("cancel", rid="cancel-1", target_request_id="task-1")); time.sleep(0.03)
    engine.handle(msg("cancel", rid="cancel-2", target_request_id="task-1"))
    events = lines(output); assert [e["type"] for e in events if e["request_id"] == "task-1"][-1] == "cancelled"
    assert [e["accepted"] for e in events if e["type"] == "cancel_ack"] == [True, False]

def test_timeout_malformed_disconnect_scenarios_are_deterministic():
    for scenario in ("timeout", "malformed", "disconnect"):
        output = io.BytesIO(); engine = FakeEngine(output, 0.001)
        engine.handle(msg("start", rid="task-1", task="demo", scenario=scenario)); time.sleep(0.01)
        data = output.getvalue(); assert data.startswith(b'{"protocol_version":1')
        if scenario == "timeout": assert len(data.splitlines()) == 1
        if scenario == "malformed": assert b"{not-json}" in data

def test_shutdown_cancels_owned_work_and_acknowledges():
    output = io.BytesIO(); engine = FakeEngine(output, 0.01)
    engine.handle(msg("start", rid="task-1", task="demo", scenario="timeout"))
    engine.handle(msg("shutdown", rid="stop-1"))
    assert engine.stopping and engine.active["task-1"].is_set()
    assert lines(output)[-1]["type"] == "shutdown_ack"
