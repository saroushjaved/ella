"""Strict primitives used by LocalForge's versioned contracts."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import PurePosixPath, PureWindowsPath
from typing import Annotated, Any, Literal, TypeAlias

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints

SCHEMA_VERSION = 1
MAX_STRUCTURED_BYTES = 64 * 1024


class SchemaModel(BaseModel):
    """Immutable, strict and fail-closed base for persisted documents."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        validate_default=True,
    )

    schema_version: Literal[1] = SCHEMA_VERSION


ShortText: TypeAlias = Annotated[
    str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=256)
]
LongText: TypeAlias = Annotated[
    str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=16_384)
]
Sha256: TypeAlias = Annotated[
    str, StringConstraints(strict=True, pattern=r"^[0-9a-f]{64}$")
]
GitObjectId: TypeAlias = Annotated[
    str, StringConstraints(strict=True, pattern=r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
]


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() != timezone.utc.utcoffset(value):
        raise ValueError("timestamp must be timezone-aware UTC")
    return value.astimezone(timezone.utc)


UtcDateTime: TypeAlias = Annotated[datetime, AfterValidator(_utc)]


def _relative_path(value: str) -> str:
    if "\x00" in value or "\\" in value or ":" in value:
        raise ValueError("relative paths must be NUL-free POSIX paths")
    path = PurePosixPath(value)
    if not value or value == "." or path.is_absolute() or ".." in path.parts:
        raise ValueError("path must be a normalized relative path without traversal")
    if str(path) != value:
        raise ValueError("path must use canonical POSIX spelling")
    return value


RelativePath: TypeAlias = Annotated[
    str,
    StringConstraints(strict=True, min_length=1, max_length=4096),
    AfterValidator(_relative_path),
]


def _absolute_path(value: str) -> str:
    if "\x00" in value:
        raise ValueError("absolute path must not contain NUL")
    windows = PureWindowsPath(value)
    posix = PurePosixPath(value)
    parts = windows.parts if windows.is_absolute() else posix.parts
    if not (windows.is_absolute() or posix.is_absolute()) or ".." in parts:
        raise ValueError("path must be absolute and traversal-free")
    return value


AbsolutePath: TypeAlias = Annotated[
    str,
    StringConstraints(strict=True, min_length=1, max_length=4096),
    AfterValidator(_absolute_path),
]


def ensure_unique(values: tuple[Any, ...], field_name: str) -> tuple[Any, ...]:
    if len(values) != len(set(values)):
        raise ValueError(f"{field_name} must not contain duplicates")
    return values


def structured_size(value: Any) -> int:
    return len(
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    )


def validate_ref(value: str) -> str:
    if len(value) > 512 or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]*", value):
        raise ValueError("invalid Git ref spelling")
    if ".." in value or "//" in value or value.endswith(("/", ".")) or "/." in value:
        raise ValueError("invalid Git ref spelling")
    return value


GitRef: TypeAlias = Annotated[str, AfterValidator(validate_ref)]
