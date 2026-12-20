import json

import pytest

from localforge.integration.assistant_provider import (AssistantProviderError, LocalAssistantProvider,
    ResponsesAssistantProvider, AssistantProviderResult)
from localforge.integration.assistant_engine import AssistantEngine
from localforge.integration.assistant_protocol import PROTOCOL_VERSION
import io
import time


class Transport:
    def __init__(self,response): self.response=response; self.calls=[]
    def post_json(self,url,**values): self.calls.append((url,values)); return self.response


CONTEXT=[{"id":"excerpt-1","file_id":1,"passage_ordinal":0,"title":"Source","text":"Evidence","sha256":"a"*64}]
MEMORY=[{"id":"memory-1","category":"preference","text":"Use citations"}]


def local_response(content=None):
    return {"model":"Qwen3.5-9B-Q4_K_M","choices":[{"message":{"role":"assistant","content":content or json.dumps({"answer":"Grounded","citations":["excerpt-1"]})}}]}


def cloud_response(content=None):
    text=content or json.dumps({"answer":"Grounded","citations":["excerpt-1"]})
    return {"model":"gpt-6-astra","output":[{"type":"message","content":[{"type":"output_text","text":text}]}]}


def test_local_is_loopback_only_and_carries_no_credentials():
    with pytest.raises(ValueError): LocalAssistantProvider("https://example.com/v1","model",Transport({}))
    transport=Transport(local_response()); provider=LocalAssistantProvider("http://127.0.0.1:8080/v1","Qwen3.5-9B-Q4_K_M",transport)
    result=provider.complete("Question",CONTEXT,MEMORY); assert result.answer=="Grounded" and result.citations==("excerpt-1",)
    url,values=transport.calls[0]; assert url=="http://127.0.0.1:8080/v1/chat/completions" and "Authorization" not in values["headers"]


def test_cloud_uses_fixed_destination_and_explicit_key():
    transport=Transport(cloud_response(json.dumps({"answer":"Hello","citations":[]}))); provider=ResponsesAssistantProvider("gpt-6-astra","secret",transport)
    with pytest.raises(AssistantProviderError, match="private_cloud_turn"):
        provider.complete("Question", CONTEXT, MEMORY)
    assert transport.calls == []
    assert provider.complete("Question", [], []).provider=="cloud"
    url,values=transport.calls[0]; assert url==ResponsesAssistantProvider.URL
    assert values["headers"]["Authorization"]=="Bearer secret"


@pytest.mark.parametrize("content,error",[("not-json","provider_output_not_json"),(json.dumps({"answer":"x","citations":["unknown"]}),"provider_citation_invalid"),(json.dumps({"answer":"x","citations":["excerpt-1","excerpt-1"]}),"provider_citation_duplicate")])
def test_outputs_fail_closed(content,error):
    provider=LocalAssistantProvider("http://localhost:8080/v1","Qwen3.5-9B-Q4_K_M",Transport(local_response(content)))
    with pytest.raises(AssistantProviderError,match=error): provider.complete("Question",CONTEXT,[])


def test_no_provider_fallback_occurs():
    class Failing:
        def post_json(self,*args,**kwargs): raise AssistantProviderError("provider_unavailable")
    provider=LocalAssistantProvider("http://localhost:8080/v1","Qwen3.5-9B-Q4_K_M",Failing())
    with pytest.raises(AssistantProviderError,match="provider_unavailable"): provider.complete("Question",CONTEXT,[])


def test_configured_endpoint_streams_provider_result_without_authority():
    class Provider:
        def complete(self,prompt,contexts,memories):
            from localforge.integration.assistant_provider import AssistantProviderResult
            assert prompt=="Question" and contexts==CONTEXT and memories==[]
            return AssistantProviderResult("Grounded",("excerpt-1",),"local","model")
    output=io.BytesIO();endpoint=AssistantEngine(Provider(),output)
    endpoint.handle({"protocol_version":PROTOCOL_VERSION,"request_id":"chat-1","type":"chat","prompt":"Question","contexts":CONTEXT,"memories":[]})
    time.sleep(.02);messages=[json.loads(line) for line in output.getvalue().splitlines()]
    assert [item["type"] for item in messages]==["accepted","chunk","success"]
    assert messages[-1]["citations"]==[{"excerpt_id":"excerpt-1"}]


def wait_for_turn(endpoint):
    deadline = time.monotonic() + 2
    while endpoint.active and time.monotonic() < deadline:
        time.sleep(.005)
    assert not endpoint.active


def turn(request_id="turn-1"):
    return {"protocol_version": 1, "request_id": request_id, "type": "chat",
            "prompt": "Question", "contexts": [], "memories": []}


@pytest.mark.parametrize("answer", [
    "\U0001F680" * 16384,  # four bytes each, two UTF-16 code units
    "\U0001F680" * 8193,   # UTF-8 fits but QString::size exceeds the limit
    "\x01" * 16384,        # JSON escaping alone exceeds the frame limit
    "\ud800",              # unpaired surrogate
], ids=["large-emoji", "utf16-overflow", "escaped-controls", "invalid-surrogate"])
def test_bad_provider_answer_fails_before_first_chunk_and_frees_connection(answer):
    class Provider:
        def complete(self, *args):
            return AssistantProviderResult(answer, (), "local", "model")

    output = io.BytesIO()
    endpoint = AssistantEngine(Provider(), output)
    endpoint.handle(turn())
    wait_for_turn(endpoint)
    messages = list(map(json.loads, output.getvalue().splitlines()))
    assert [frame["type"] for frame in messages] == ["accepted", "failure"]
    assert messages[-1]["code"] in {"answer_too_large", "invalid_answer"}
    assert len(output.getvalue()) < 512
    answer = "Recovered"
    endpoint.handle(turn("turn-2"))
    wait_for_turn(endpoint)
    messages = list(map(json.loads, output.getvalue().splitlines()))
    assert [frame["type"] for frame in messages[2:]] == ["accepted", "chunk", "success"]
    assert messages[-1]["answer"] == answer


def test_maximum_utf16_answer_is_reassembled_without_splitting_a_surrogate():
    answer = "\U0001F680" * 8192
    transport = Transport(local_response(json.dumps({"answer": answer, "citations": []})))
    endpoint = AssistantEngine(LocalAssistantProvider(
        "http://localhost:8080/v1", "Qwen3.5-9B-Q4_K_M", transport), io.BytesIO())
    endpoint.handle(turn())
    wait_for_turn(endpoint)
    messages = list(map(json.loads, endpoint.out.getvalue().splitlines()))
    assert messages[-1]["type"] == "success"
    assert "".join(m["text"] for m in messages if m["type"] == "chunk") == answer
    assert messages[-1]["answer"] == answer


def test_broken_writer_does_not_leak_active_state():
    class BrokenWriter:
        def write(self, data):
            raise BrokenPipeError

    endpoint = AssistantEngine(None, BrokenWriter())
    with pytest.raises(BrokenPipeError):
        endpoint.handle(turn())
    assert not endpoint.active


@pytest.mark.parametrize("cloud", [False, True])
def test_cancel_interrupts_active_http_without_replay(monkeypatch, cloud):
    import http.client
    import threading
    from localforge.integration.assistant_provider import CancellableJsonTransport

    waiting, interrupted, drained = threading.Event(), threading.Event(), threading.Event()
    sent = []

    class Connection:
        def __init__(self, *args, **kwargs):
            self.sock = self

        def connect(self):
            pass

        def settimeout(self, timeout):
            pass

        def request(self, method, path, body, headers):
            sent.append((method, path))

        def getresponse(self):
            waiting.set()
            assert interrupted.wait(2)
            raise ConnectionError

        def shutdown(self, how):
            interrupted.set()

        def close(self):
            drained.set()

    monkeypatch.setattr(http.client, "HTTPSConnection", Connection)
    monkeypatch.setattr(http.client, "HTTPConnection", Connection)
    transport = CancellableJsonTransport(loopback_only=not cloud)
    provider = (ResponsesAssistantProvider("model", "synthetic", transport) if cloud else
                LocalAssistantProvider("http://127.0.0.1:9000/v1", "model", transport))
    endpoint = AssistantEngine(provider, io.BytesIO())
    endpoint.handle(turn())
    assert waiting.wait(2)
    endpoint.handle({"protocol_version": 1, "request_id": "cancel-1", "type": "cancel",
                     "target_request_id": "turn-1"})
    endpoint.drain()
    assert interrupted.is_set() and drained.is_set()
    assert sent == [("POST", "/v1/responses" if cloud else "/v1/chat/completions")]
    assert not endpoint.active
    assert [json.loads(line)["type"] for line in endpoint.out.getvalue().splitlines()] == [
        "accepted", "cancel_ack", "cancelled"]


@pytest.mark.parametrize("model", ["other", "Qwen3.5-9B-Q4_K_M"])
def test_managed_server_checks_model_identity(monkeypatch, model):
    import threading
    from localforge.integration.managed_qwen import QwenTransport, WORKER_MODEL

    transport = QwenTransport("http://127.0.0.1:8080/v1", "synthetic")
    response = io.BytesIO(json.dumps({"data": [{"id": model}]}).encode())
    response.status = 200
    monkeypatch.setattr(transport.opener, "open", lambda *a, **k: response)
    if model == WORKER_MODEL:
        transport.wait_ready(threading.Event())
    else:
        with pytest.raises(AssistantProviderError, match="worker_identity"):
            transport.wait_ready(threading.Event())
