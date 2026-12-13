"""Canonical JSON serialization for versioned LocalForge documents."""

from __future__ import annotations

import hashlib
import json
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from localforge.domain._base import SCHEMA_VERSION
from localforge.errors import SerializationError, UnsupportedSchemaVersionError

ModelT = TypeVar("ModelT", bound=BaseModel)


def canonical_json_bytes(model: BaseModel) -> bytes:
    """Return deterministic UTF-8 JSON suitable for content hashing."""

    try:
        document = model.model_dump(mode="json", round_trip=True)
        return json.dumps(
            document,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise SerializationError(f"document is not canonical-JSON serializable: {exc}") from exc


def canonical_sha256(model: BaseModel) -> str:
    return hashlib.sha256(canonical_json_bytes(model)).hexdigest()


def parse_json_model(data: bytes | str, model_type: type[ModelT]) -> ModelT:
    """Decode one supported version and reject unknown fields or versions."""

    try:
        raw = json.loads(data)
    except (json.JSONDecodeError, UnicodeDecodeError, TypeError) as exc:
        raise SerializationError(f"invalid JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise SerializationError("top-level JSON value must be an object")
    version = raw.get("schema_version")
    if version != SCHEMA_VERSION:
        raise UnsupportedSchemaVersionError(
            f"unsupported schema_version {version!r}; expected {SCHEMA_VERSION}"
        )
    try:
        return model_type.model_validate_json(
            json.dumps(raw, separators=(",", ":"), ensure_ascii=False)
        )
    except ValidationError as exc:
        raise SerializationError(f"document does not match {model_type.__name__}: {exc}") from exc
