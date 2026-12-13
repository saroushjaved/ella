"""Bounded local protocol for ELLA's no-authority assistant endpoint."""
from __future__ import annotations

import json
import re
from typing import Any

PROTOCOL_VERSION = 1
MAX_FRAME_BYTES = 65_536
MAX_PROMPT_CHARS = 8_192
MAX_ANSWER_CHARS = 16_384
MAX_EXCERPTS = 12
MAX_EXCERPT_CHARS = 4_096
MAX_MEMORIES = 10
MAX_MEMORY_CHARS = 1_024
REQUEST_ID = re.compile(r"^[A-Za-z0-9-]{1,64}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
SCENARIOS = ("success", "failure", "cancellation", "timeout", "idle_timeout", "malformed", "disconnect")


class AssistantProtocolError(ValueError):
    pass


def validate_common(message: dict[str, Any]) -> None:
    if type(message.get("protocol_version")) is not int or message["protocol_version"] != PROTOCOL_VERSION:
        raise AssistantProtocolError("version_mismatch")
    if type(message.get("request_id")) is not str or not REQUEST_ID.fullmatch(message["request_id"]):
        raise AssistantProtocolError("invalid_request_id")
    if type(message.get("type")) is not str:
        raise AssistantProtocolError("invalid_type")


def encode(message: dict[str, Any]) -> bytes:
    validate_common(message)
    data = json.dumps(message, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8") + b"\n"
    if len(data) > MAX_FRAME_BYTES:
        raise AssistantProtocolError("frame_too_large")
    return data


def decode(frame: bytes) -> dict[str, Any]:
    if not frame or len(frame) > MAX_FRAME_BYTES or not frame.endswith(b"\n"):
        raise AssistantProtocolError("invalid_frame")
    try:
        value = json.loads(frame)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AssistantProtocolError("malformed_json") from exc
    if type(value) is not dict:
        raise AssistantProtocolError("message_not_object")
    validate_common(value)
    return value


def _exact(value: Any, keys: set[str]) -> dict[str, Any]:
    if type(value) is not dict or set(value) != keys:
        raise AssistantProtocolError("invalid_nested_object")
    return value


def validate_request(message: dict[str, Any]) -> None:
    validate_common(message)
    kind = message["type"]
    allowed = {
        "hello": {"protocol_version", "request_id", "type", "client"},
        "chat": {"protocol_version", "request_id", "type", "prompt", "contexts", "memories", "simulation_scenario", "options"},
        "cancel": {"protocol_version", "request_id", "type", "target_request_id"},
        "shutdown": {"protocol_version", "request_id", "type"},
    }
    if kind not in allowed or set(message) - allowed[kind]:
        raise AssistantProtocolError("invalid_request")
    if kind == "chat":
        prompt, contexts, memories = message.get("prompt"), message.get("contexts"), message.get("memories")
        if type(prompt) is not str or not 1 <= len(prompt) <= MAX_PROMPT_CHARS:
            raise AssistantProtocolError("invalid_prompt")
        if type(contexts) is not list or len(contexts) > MAX_EXCERPTS:
            raise AssistantProtocolError("invalid_contexts")
        for raw in contexts:
            item = _exact(raw, {"id", "file_id", "passage_ordinal", "title", "text", "sha256"})
            if (type(item["id"]) is not str or not REQUEST_ID.fullmatch(item["id"])
                    or type(item["file_id"]) is not int or item["file_id"] < 0
                    or type(item["passage_ordinal"]) is not int or item["passage_ordinal"] < 0
                    or type(item["title"]) is not str or len(item["title"]) > 512
                    or type(item["text"]) is not str or len(item["text"]) > MAX_EXCERPT_CHARS
                    or type(item["sha256"]) is not str or not SHA256.fullmatch(item["sha256"])):
                raise AssistantProtocolError("invalid_context")
        if type(memories) is not list or len(memories) > MAX_MEMORIES:
            raise AssistantProtocolError("invalid_memories")
        for raw in memories:
            item = _exact(raw, {"id", "category", "text"})
            if (type(item["id"]) is not str or not REQUEST_ID.fullmatch(item["id"])
                    or type(item["category"]) is not str or len(item["category"]) > 64
                    or type(item["text"]) is not str or len(item["text"]) > MAX_MEMORY_CHARS):
                raise AssistantProtocolError("invalid_memory")
        if len({item["id"] for item in contexts}) != len(contexts) or len({item["id"] for item in memories}) != len(memories):
            raise AssistantProtocolError("duplicate_context_id")
        if "options" in message:
            options = _exact(message["options"], {"intent", "route", "history", "style"})
            if options["intent"] not in ("chat", "library") or options["route"] not in ("auto", "local", "hybrid"):
                raise AssistantProtocolError("invalid_turn_options")
            if bool(contexts) != (options["intent"] == "library"):
                raise AssistantProtocolError("invalid_evidence_intent")
            history = options["history"]
            if type(history) is not list or len(history) > 12 or len(history) % 2:
                raise AssistantProtocolError("invalid_history")
            for i, raw in enumerate(history):
                entry = _exact(raw, {"role", "text"})
                if entry["role"] != ("user" if i % 2 == 0 else "assistant") or type(entry["text"]) is not str or not entry["text"]:
                    raise AssistantProtocolError("invalid_history")
            if sum(len(entry["text"]) for entry in history) > 12000:
                raise AssistantProtocolError("invalid_history")
            style = _exact(options["style"], {"tone", "length", "language"})
            if (style["tone"] not in ("warm", "formal", "direct")
                    or style["length"] not in ("balanced", "short", "detailed")
                    or style["language"] not in ("auto", "en", "fa")):
                raise AssistantProtocolError("invalid_style")
        if message.get("simulation_scenario", "success") not in SCENARIOS:
            raise AssistantProtocolError("invalid_scenario")
    if kind == "cancel" and (type(message.get("target_request_id")) is not str
                              or not REQUEST_ID.fullmatch(message["target_request_id"])):
        raise AssistantProtocolError("invalid_cancel")
