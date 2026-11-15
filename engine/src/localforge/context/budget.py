"""Deterministic, conservative accounting for local-worker context."""

from __future__ import annotations

import json
from typing import Any

from pydantic import Field, model_validator

from localforge.domain._base import SchemaModel

DEFAULT_INPUT_TOKEN_LIMIT = 2_816
DEFAULT_OUTPUT_TOKEN_LIMIT = 1_024
DEFAULT_CONTEXT_WINDOW = 4_096
DEFAULT_SAFETY_MARGIN = 256


class ContextBudget(SchemaModel):
    """Rendered-input budget and its already-reserved contributors.

    The estimator deliberately charges one token per UTF-8 byte.  That is more
    conservative than the tokenizers used by the approved local model and is
    deterministic without importing a model-specific tokenizer into M4.
    """

    input_limit: int = Field(default=DEFAULT_INPUT_TOKEN_LIMIT, ge=1, le=1_000_000)
    rendered_message_tokens: int = Field(default=0, ge=0, le=1_000_000)
    tool_schema_tokens: int = Field(default=0, ge=0, le=1_000_000)
    tool_result_tokens: int = Field(default=0, ge=0, le=1_000_000)
    history_tokens: int = Field(default=0, ge=0, le=1_000_000)

    @property
    def reserved_tokens(self) -> int:
        return (
            self.rendered_message_tokens
            + self.tool_schema_tokens
            + self.tool_result_tokens
            + self.history_tokens
        )

    @property
    def available_tokens(self) -> int:
        return self.input_limit - self.reserved_tokens

    @model_validator(mode="after")
    def reserves_fit(self) -> "ContextBudget":
        if self.reserved_tokens >= self.input_limit:
            raise ValueError("context reserves must leave room for required task context")
        return self


def canonical_json_bytes(value: Any) -> bytes:
    """Encode one JSON-compatible value in the context hashing format."""

    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def estimate_utf8_tokens(value: str | bytes) -> int:
    """Return a deterministic upper estimate for rendered tokens."""

    encoded = value.encode("utf-8") if isinstance(value, str) else value
    return len(encoded)


def estimate_json_tokens(value: Any) -> int:
    return estimate_utf8_tokens(canonical_json_bytes(value))
