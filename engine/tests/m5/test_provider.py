from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any, Mapping
from uuid import UUID

import pytest
from pydantic import JsonValue, ValidationError

from localforge.errors import ProviderProtocolError
from localforge.models import (
    CancellationToken,
    LlamaCppEndpoint,
    MessageRole,
    ModelMessage,
    ModelRequest,
    ModelRole,
    OpenAICompatibleProvider,
    ProviderHealthStatus,
    ScriptedInferenceProvider,
    ScriptedResponse,
    build_llama_provider,
)

from .conftest import ATTEMPT_ID, OPERATION_ID, SESSION_ID, action_json


class RecordingTransport:
    def __init__(self, response: Mapping[str, Any], models: Mapping[str, Any] | None = None):
        self.response = response
        self.models = models or {"data": [{"id": "local-model"}]}
        self.posts: list[tuple[str, Mapping[str, str], Mapping[str, JsonValue], int]] = []
        self.gets: list[tuple[str, Mapping[str, str], int]] = []

    async def post_json(self, url, *, headers, document, max_response_bytes):
        self.posts.append((url, dict(headers), dict(document), max_response_bytes))
        return self.response

    async def get_json(self, url, *, headers, max_response_bytes):
        self.gets.append((url, dict(headers), max_response_bytes))
        return self.models


def _request() -> ModelRequest:
    return ModelRequest(
        call_id=UUID("60000000-0000-4000-8000-000000000006"),
        operation_id=OPERATION_ID,
        session_id=SESSION_ID,
        attempt_id=ATTEMPT_ID,
        role=ModelRole.WORKER,
        provider="openai_compatible",
        model="local-model",
        source_hash="a" * 64,
        context_hash="b" * 64,
        prompt_version="worker-v1",
        messages=(
            ModelMessage(role=MessageRole.SYSTEM, content="policy"),
            ModelMessage(role=MessageRole.USER, content="context"),
        ),
        response_schema={"type": "object", "additionalProperties": False},
        estimated_input_tokens=10,
        max_input_tokens=100,
        max_output_tokens=50,
        timeout_seconds=1,
    )


def _raw_response(**overrides):
    result = {
        "id": "response-1",
        "model": "local-model",
        "choices": [{
            "index": 0,
            "message": {"role": "assistant", "content": action_json("complete", summary="done")},
            "finish_reason": "stop",
        }],
        "usage": {
            "prompt_tokens": 20,
            "completion_tokens": 5,
            "prompt_tokens_details": {"cached_tokens": 3, "cache_write_tokens": 2},
            "completion_tokens_details": {"reasoning_tokens": 1},
        },
    }
    result.update(overrides)
    return result


def test_openai_compatible_adapter_maps_schema_and_usage_without_network() -> None:
    transport = RecordingTransport(_raw_response())
    provider = OpenAICompatibleProvider(
        base_url="http://127.0.0.1:8080/v1",
        model="local-model",
        transport=transport,
        bearer_token="0123456789abcdef",
        clock=lambda: datetime(2026, 9, 21, tzinfo=timezone.utc),
    )

    response = asyncio.run(provider.complete(_request(), cancel=CancellationToken()))
    health = asyncio.run(provider.health())

    assert response.usage.input_tokens == 20
    assert response.usage.cached_tokens == 3
    assert response.usage.reasoning_tokens == 1
    assert health.status is ProviderHealthStatus.HEALTHY
    url, headers, body, _ = transport.posts[0]
    assert url == "http://127.0.0.1:8080/v1/chat/completions"
    assert headers["Authorization"] == "Bearer 0123456789abcdef"
    assert body["stream"] is False
    assert body["temperature"] == 0.0
    assert body["response_format"]["json_schema"]["strict"] is True
    assert transport.gets[0][0] == "http://127.0.0.1:8080/v1/models"


@pytest.mark.parametrize(
    "response",
    [
        _raw_response(id=""),
        _raw_response(model="other"),
        _raw_response(choices=[]),
        _raw_response(usage=None),
        _raw_response(usage={"prompt_tokens": 1, "completion_tokens": True}),
        _raw_response(usage={"prompt_tokens": 1, "completion_tokens": 1, "prompt_tokens_details": {"cached_tokens": 2}}),
    ],
)
def test_openai_compatible_adapter_rejects_malformed_responses(response) -> None:
    provider = OpenAICompatibleProvider(
        base_url="http://127.0.0.1:8080/v1",
        model="local-model",
        transport=RecordingTransport(response),
    )
    with pytest.raises(ProviderProtocolError):
        asyncio.run(provider.complete(_request(), cancel=CancellationToken()))


def test_llama_endpoint_is_literal_loopback_and_builder_is_inert() -> None:
    for invalid in (
        "https://127.0.0.1:8080/v1",
        "http://localhost:8080/v1",
        "http://192.168.1.10:8080/v1",
    ):
        with pytest.raises(ValidationError):
            LlamaCppEndpoint(base_url=invalid, bearer_token="0123456789abcdef")

    endpoint = LlamaCppEndpoint(
        base_url="http://[::1]:8080/v1",
        model="local-model",
        bearer_token="0123456789abcdef",
    )
    transport = RecordingTransport(_raw_response())
    provider = build_llama_provider(endpoint, transport=transport)
    assert provider.chat_url == "http://[::1]:8080/v1/chat/completions"
    assert transport.posts == []


def test_scripted_provider_rejects_impossible_cache_accounting() -> None:
    provider = ScriptedInferenceProvider((
        ScriptedResponse(
            action_json("complete", summary="done"),
            input_tokens=1,
            cached_tokens=2,
        ),
    ), provider="openai_compatible", model="local-model")
    with pytest.raises(ProviderProtocolError, match="cache"):
        asyncio.run(provider.complete(_request(), cancel=CancellationToken()))

