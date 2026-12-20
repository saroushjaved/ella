from __future__ import annotations

import json
import re
from typing import Any

PROTOCOL_VERSION = 1
MAX_FRAME_BYTES = 65_536
MAX_TASK_CHARS = 4_096
REQUEST_ID = re.compile(r"^[A-Za-z0-9-]{1,64}$")
SCENARIOS = ("success", "failure", "cancellation", "timeout", "malformed", "disconnect")

class ProtocolError(ValueError):
    pass

def encode(message: dict[str, Any]) -> bytes:
    validate_common(message)
    data = json.dumps(message, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8") + b"\n"
    if len(data) > MAX_FRAME_BYTES:
        raise ProtocolError("frame_too_large")
    return data

def decode(frame: bytes) -> dict[str, Any]:
    if not frame or len(frame) > MAX_FRAME_BYTES or not frame.endswith(b"\n"):
        raise ProtocolError("invalid_frame")
    try:
        value = json.loads(frame)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProtocolError("malformed_json") from exc
    if type(value) is not dict:
        raise ProtocolError("message_not_object")
    validate_common(value)
    return value

def validate_common(message: dict[str, Any]) -> None:
    if type(message.get("protocol_version")) is not int or message["protocol_version"] != PROTOCOL_VERSION:
        raise ProtocolError("version_mismatch")
    if type(message.get("request_id")) is not str or not REQUEST_ID.fullmatch(message["request_id"]):
        raise ProtocolError("invalid_request_id")
    if type(message.get("type")) is not str:
        raise ProtocolError("invalid_type")

def validate_request(message: dict[str, Any]) -> None:
    validate_common(message)
    kind = message["type"]
    allowed = {"hello": {"type", "protocol_version", "request_id", "client"},
               "start": {"type", "protocol_version", "request_id", "task", "scenario", "confirmed", "expected_project_version"},
               "cancel": {"type", "protocol_version", "request_id", "target_request_id"},
               "pause": {"type", "protocol_version", "request_id", "target_request_id"},
               "observe": {"type", "protocol_version", "request_id", "expected_project_version"},
               "plan": {"type", "protocol_version", "request_id", "confirmed", "expected_project_version"},
               "recover": {"type", "protocol_version", "request_id", "confirmed", "expected_project_version"},
               "projects": {"type", "protocol_version", "request_id"},
               "prepare": {"type", "protocol_version", "request_id", "review"},
               "shutdown": {"type", "protocol_version", "request_id"}}
    if kind not in allowed or set(message) - allowed[kind]:
        raise ProtocolError("invalid_request")
    if kind == "start":
        task, scenario = message.get("task"), message.get("scenario")
        if type(task) is not str or not 1 <= len(task) <= MAX_TASK_CHARS or scenario not in SCENARIOS:
            raise ProtocolError("invalid_start")
        if "confirmed" in message and type(message["confirmed"]) is not bool:
            raise ProtocolError("invalid_start")
        if "expected_project_version" in message and (type(message["expected_project_version"]) is not int or message["expected_project_version"] < 0):
            raise ProtocolError("invalid_start")
    if kind == "prepare" and "review" in message and type(message["review"]) is not bool:
        raise ProtocolError("invalid_review")
    if kind in {"plan", "recover", "observe"}:
        if type(message.get("expected_project_version")) is not int or message["expected_project_version"] < 0:
            raise ProtocolError("invalid_version")
        if kind != "observe" and type(message.get("confirmed")) is not bool:
            raise ProtocolError("invalid_confirmation")
    if kind in {"cancel", "pause"} and (type(message.get("target_request_id")) is not str or not REQUEST_ID.fullmatch(message["target_request_id"])):
        raise ProtocolError("invalid_cancel")
