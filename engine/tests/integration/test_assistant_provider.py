import json

import pytest

from localforge.integration.assistant_provider import (AssistantProviderError, LocalAssistantProvider,
    ResponsesAssistantProvider)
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
