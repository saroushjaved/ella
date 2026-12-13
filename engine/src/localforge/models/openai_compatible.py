"""OpenAI-compatible chat-completions adapter with an injectable transport."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any, Protocol
from urllib.parse import urlsplit, urlunsplit

from pydantic import JsonValue

from localforge.domain.events import BillingState, ModelUsage
from localforge.errors import ProviderProtocolError
from localforge.models.protocol import (
    CancellationToken,
    FinishReason,
    ModelRequest,
    ModelResponse,
    ProviderHealth,
    ProviderHealthStatus,
    await_with_cancel,
)

MAX_HTTP_RESPONSE_BYTES = 4 * 1024 * 1024
MAX_HTTP_HEADER_BYTES = 64 * 1024


class ChatCompletionTransport(Protocol):
    async def post_json(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        document: Mapping[str, JsonValue],
        max_response_bytes: int,
    ) -> Mapping[str, Any]: ...

    async def get_json(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        max_response_bytes: int,
    ) -> Mapping[str, Any]: ...


def _endpoint(base_url: str, suffix: str) -> str:
    parsed = urlsplit(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("OpenAI-compatible base URL must be absolute HTTP(S)")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("OpenAI-compatible base URL must not contain credentials/query/fragment")
    path = parsed.path.rstrip("/")
    return urlunsplit((parsed.scheme, parsed.netloc, path + suffix, "", ""))


def _strict_int(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ProviderProtocolError(f"provider field {field} must be a nonnegative integer")
    return value


class OpenAICompatibleProvider:
    """Map provider-neutral requests to `/v1/chat/completions`."""

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        transport: ChatCompletionTransport,
        bearer_token: str | None = None,
        provider_name: str = "openai_compatible",
        health_timeout_seconds: float = 10.0,
        provider_options: Mapping[str, JsonValue] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if not model.strip() or len(model) > 256:
            raise ValueError("model must be 1..256 nonblank characters")
        if bearer_token is not None and (not bearer_token or "\r" in bearer_token or "\n" in bearer_token):
            raise ValueError("bearer token must be nonempty and header-safe")
        if not 0 < health_timeout_seconds <= 60:
            raise ValueError("health timeout must be between 0 and 60 seconds")
        self.base_url = base_url.rstrip("/")
        self.chat_url = _endpoint(base_url, "/chat/completions")
        self.models_url = _endpoint(base_url, "/models")
        self.model = model.strip()
        self.provider_name = provider_name
        self.transport = transport
        self.bearer_token = bearer_token
        self.health_timeout_seconds = health_timeout_seconds
        self.provider_options = dict(provider_options or {})
        self.clock = clock or (lambda: datetime.now(UTC))

    @property
    def provider(self) -> str:
        """Provider identity used by the conductor's provider-neutral worker path."""

        return self.provider_name

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if self.bearer_token is not None:
            headers["Authorization"] = f"Bearer {self.bearer_token}"
        return headers

    def _request_options(self, request: ModelRequest) -> Mapping[str, JsonValue]:
        return self.provider_options

    async def complete(
        self,
        request: ModelRequest,
        *,
        cancel: CancellationToken,
    ) -> ModelResponse:
        cancel.raise_if_cancelled()
        if request.provider != self.provider_name or request.model != self.model:
            raise ProviderProtocolError("model request targets another configured provider")
        document: dict[str, JsonValue] = {
            "model": self.model,
            "messages": [
                {"role": message.role.value, "content": message.content}
                for message in request.messages
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": f"localforge_{request.role.value}_action",
                    "strict": True,
                    "schema": request.response_schema,
                },
            },
            "max_tokens": request.max_output_tokens,
            "temperature": request.temperature,
            "stream": False,
        }
        for key, value in self._request_options(request).items():
            if key in document:
                raise ValueError(f"provider option collides with canonical request field: {key}")
            document[key] = value
        started = time.perf_counter_ns()
        raw = await await_with_cancel(
            self.transport.post_json(
                self.chat_url,
                headers=self._headers(),
                document=document,
                max_response_bytes=MAX_HTTP_RESPONSE_BYTES,
            ),
            cancel=cancel,
            timeout_seconds=request.timeout_seconds,
        )
        latency_ms = max(0, (time.perf_counter_ns() - started) // 1_000_000)
        return self._parse_response(raw, request, latency_ms)

    def _parse_response(
        self, raw: Mapping[str, Any], request: ModelRequest, latency_ms: int
    ) -> ModelResponse:
        response_id = raw.get("id")
        response_model = raw.get("model")
        choices = raw.get("choices")
        usage_raw = raw.get("usage")
        if not isinstance(response_id, str) or not response_id.strip() or len(response_id) > 256:
            raise ProviderProtocolError("provider response has an invalid ID")
        if response_model != self.model:
            raise ProviderProtocolError("provider response model does not match the request")
        if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
            raise ProviderProtocolError("provider response must contain exactly one choice")
        choice = choices[0]
        message = choice.get("message")
        if not isinstance(message, dict) or set(message).difference({"role", "content", "refusal", "reasoning_content"}):
            raise ProviderProtocolError("provider response message has an unsupported shape")
        reasoning_content = message.get('reasoning_content')
        if reasoning_content is not None and (not isinstance(reasoning_content,str) or len(reasoning_content)>1_048_576):
            raise ProviderProtocolError('provider reasoning metadata has an unsupported shape')
        if message.get("role") != "assistant" or not isinstance(message.get("content"), str):
            raise ProviderProtocolError("provider response omits assistant text content")
        content = message["content"]
        if not content or len(content) > 1_048_576:
            raise ProviderProtocolError("provider response content is empty or oversized")
        try:
            finish_reason = FinishReason(choice.get("finish_reason"))
        except (TypeError, ValueError) as exc:
            raise ProviderProtocolError("provider returned an unsupported finish reason") from exc
        if not isinstance(usage_raw, dict):
            raise ProviderProtocolError("provider response omits token usage")
        input_tokens = _strict_int(usage_raw.get("prompt_tokens"), "prompt_tokens")
        output_tokens = _strict_int(usage_raw.get("completion_tokens"), "completion_tokens")
        prompt_details = usage_raw.get("prompt_tokens_details") or {}
        completion_details = usage_raw.get("completion_tokens_details") or {}
        if not isinstance(prompt_details, dict) or not isinstance(completion_details, dict):
            raise ProviderProtocolError("provider token detail fields must be objects")
        cached = _strict_int(prompt_details.get("cached_tokens", 0), "cached_tokens")
        cache_write = _strict_int(
            prompt_details.get("cache_write_tokens", 0), "cache_write_tokens"
        )
        reasoning_raw = completion_details.get("reasoning_tokens")
        reasoning = (
            None
            if reasoning_raw is None
            else _strict_int(reasoning_raw, "reasoning_tokens")
        )
        if cached + cache_write > input_tokens:
            raise ProviderProtocolError("provider cached token counts exceed input tokens")
        usage = ModelUsage(
            call_id=request.call_id,
            provider=self.provider_name,
            model=self.model,
            request_id=response_id,
            input_tokens=input_tokens,
            cached_tokens=cached,
            cache_write_tokens=cache_write,
            output_tokens=output_tokens,
            reasoning_tokens=reasoning,
            latency_ms=latency_ms,
            estimated_cost_usd=0.0,
            billing_state=BillingState.SETTLED,
        )
        return ModelResponse(
            call_id=request.call_id,
            response_id=response_id,
            provider=self.provider_name,
            model=self.model,
            content=content,
            finish_reason=finish_reason,
            usage=usage,
        )

    async def health(self) -> ProviderHealth:
        status = ProviderHealthStatus.UNHEALTHY
        detail = "Provider health request failed."
        try:
            raw = await asyncio.wait_for(
                self.transport.get_json(
                    self.models_url,
                    headers=self._headers(),
                    max_response_bytes=MAX_HTTP_RESPONSE_BYTES,
                ),
                timeout=self.health_timeout_seconds,
            )
            models = raw.get("data")
            if not isinstance(models, list):
                raise ProviderProtocolError("provider model inventory is malformed")
            identifiers = {
                item.get("id")
                for item in models
                if isinstance(item, dict) and isinstance(item.get("id"), str)
            }
            if self.model not in identifiers:
                detail = "Configured model is absent from provider inventory."
            else:
                status = ProviderHealthStatus.HEALTHY
                detail = "Configured model is available."
        except Exception:  # noqa: BLE001, S110 - health probes fail closed
            pass
        checked = self.clock()
        if checked.tzinfo is None:
            raise ValueError("provider clock must return an aware UTC timestamp")
        return ProviderHealth(
            provider=self.provider_name,
            model=self.model,
            status=status,
            detail=detail,
            checked_at=checked.astimezone(UTC),
        )


class AsyncHttpJsonTransport:
    """Small async HTTP/1.1 JSON transport for the local llama.cpp endpoint."""

    async def post_json(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        document: Mapping[str, JsonValue],
        max_response_bytes: int,
    ) -> Mapping[str, Any]:
        body = json.dumps(
            document,
            # llama.cpp preserves schema property order when building its
            # grammar. Sorting forces arguments before the tool name and
            # patch content before operation/path, corrupting decision order.
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
        return await self._request("POST", url, headers, body, max_response_bytes)

    async def get_json(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        max_response_bytes: int,
    ) -> Mapping[str, Any]:
        return await self._request("GET", url, headers, b"", max_response_bytes)

    async def _request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes,
        max_response_bytes: int,
    ) -> Mapping[str, Any]:
        parsed = urlsplit(url)
        if parsed.scheme != "http" or not parsed.hostname:
            raise ProviderProtocolError("local async transport accepts only plain HTTP")
        port = parsed.port or 80
        target = parsed.path or "/"
        if parsed.query:
            target += "?" + parsed.query
        reader, writer = await asyncio.open_connection(parsed.hostname, port)
        try:
            lines = [
                f"{method} {target} HTTP/1.1",
                f"Host: {parsed.hostname}:{port}",
                "Connection: close",
                f"Content-Length: {len(body)}",
            ]
            for key, value in headers.items():
                if "\r" in key or "\n" in key or "\r" in value or "\n" in value:
                    raise ProviderProtocolError("HTTP headers contain newline characters")
                lines.append(f"{key}: {value}")
            writer.write(("\r\n".join(lines) + "\r\n\r\n").encode("ascii") + body)
            await writer.drain()
            try:
                header = await reader.readuntil(b"\r\n\r\n")
            except (asyncio.IncompleteReadError, asyncio.LimitOverrunError) as exc:
                raise ProviderProtocolError("provider returned malformed HTTP headers") from exc
            if len(header) > MAX_HTTP_HEADER_BYTES:
                raise ProviderProtocolError("provider HTTP headers exceed their limit")
            header_lines = header[:-4].split(b"\r\n")
            try:
                status_parts = header_lines[0].decode("ascii").split(" ", 2)
                status = int(status_parts[1])
            except (IndexError, UnicodeError, ValueError) as exc:
                raise ProviderProtocolError("provider returned an invalid HTTP status") from exc
            response_headers: dict[str, str] = {}
            for raw_line in header_lines[1:]:
                if b":" not in raw_line:
                    raise ProviderProtocolError("provider returned a malformed HTTP header")
                key, value = raw_line.split(b":", 1)
                name = key.decode("ascii").strip().casefold()
                if name in response_headers:
                    raise ProviderProtocolError("provider returned duplicate HTTP headers")
                response_headers[name] = value.decode("ascii").strip()
            if status != 200:
                raise ProviderProtocolError(f"provider HTTP request failed with status {status}")
            length_text = response_headers.get("content-length")
            if length_text is None:
                data = await reader.read(max_response_bytes + 1)
            else:
                try:
                    length = int(length_text)
                except ValueError as exc:
                    raise ProviderProtocolError("provider Content-Length is invalid") from exc
                if length < 0 or length > max_response_bytes:
                    raise ProviderProtocolError("provider response exceeds its byte limit")
                try:
                    data = await reader.readexactly(length)
                except asyncio.IncompleteReadError as exc:
                    raise ProviderProtocolError("provider response body was truncated") from exc
            if len(data) > max_response_bytes:
                raise ProviderProtocolError("provider response exceeds its byte limit")
            try:
                document = json.loads(data)
            except (UnicodeError, json.JSONDecodeError) as exc:
                raise ProviderProtocolError("provider response is not valid JSON") from exc
            if not isinstance(document, dict):
                raise ProviderProtocolError("provider response JSON must be an object")
            return document
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass
