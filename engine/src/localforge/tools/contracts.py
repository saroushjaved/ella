"""Strict provider-neutral contracts for the LocalForge worker tool surface."""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Literal, Mapping, TypeAlias
from uuid import UUID

from pydantic import UUID4, Field, JsonValue, field_validator, model_validator

from localforge.domain._base import SchemaModel, Sha256, ShortText
from localforge.domain.execution import ArtifactRef
from localforge.errors import PathSecurityError
from localforge.profiles.python import PythonProfile, TrustedCheck, validate_check_id
from localforge.repository.exchange import SnapshotManifest
from localforge.security.paths import validate_path_set, validate_relative_path

MAX_TOOL_TEXT_BYTES = 16 * 1024 * 1024
ToolName: TypeAlias = Literal[
    "read_file",
    "search_code",
    "list_directory",
    "apply_patch",
    "git_diff",
    "git_status",
    "run_check",
]


def _secure_path(value: str) -> str:
    try:
        return validate_relative_path(value)
    except PathSecurityError as exc:
        raise ValueError(str(exc)) from exc


def _root_or_secure_path(value: str) -> str:
    return value if value == "" else _secure_path(value)


class ToolRequest(SchemaModel):
    """Approved outer envelope; the registry validates name-specific arguments."""

    call_id: UUID4
    operation_id: UUID4
    session_id: UUID4
    attempt_id: UUID4
    source_hash: Sha256
    name: ToolName
    arguments: dict[str, JsonValue]


class ToolResult(SchemaModel):
    call_id: UUID4
    ok: bool
    value: JsonValue | None = None
    error_class: ShortText | None = None
    stdout: str | None = None
    stderr: str | None = None
    truncated: bool = False
    duration_ms: int = Field(ge=0, le=604_800_000)
    artifact_refs: tuple[ArtifactRef, ...] = Field(default=(), max_length=128)

    @model_validator(mode="after")
    def outcome_is_consistent(self) -> "ToolResult":
        if self.ok and self.error_class is not None:
            raise ValueError("successful tool result must not include error_class")
        if not self.ok and self.error_class is None:
            raise ValueError("failed tool result requires error_class")
        return self


class ReadFileArguments(SchemaModel):
    path: str = Field(min_length=1, max_length=4096)
    expected_sha256: Sha256 | None = None
    start_line: int = Field(default=1, ge=1, le=10_000_000)
    end_line: int | None = Field(default=None, ge=1, le=10_000_000)
    # UTF-8 byte offset within the selected line range, for bounded continuation.
    byte_offset: int = Field(default=0, ge=0, le=1024 * 1024)
    max_bytes: int = Field(default=256 * 1024, ge=1, le=1024 * 1024)

    @field_validator("path")
    @classmethod
    def path_is_secure(cls, value: str) -> str:
        return _secure_path(value)

    @model_validator(mode="after")
    def lines_are_ordered(self) -> "ReadFileArguments":
        if self.end_line is not None and self.end_line < self.start_line:
            raise ValueError("end_line must not precede start_line")
        return self


class SearchCodeArguments(SchemaModel):
    query: str = Field(min_length=1, max_length=4096)
    path: str = Field(default="", max_length=4096)
    case_sensitive: bool = True
    max_results: int = Field(default=50, ge=1, le=500)

    @field_validator("query")
    @classmethod
    def query_is_text(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("search query must not contain NUL")
        return value

    @field_validator("path")
    @classmethod
    def path_is_secure(cls, value: str) -> str:
        return _root_or_secure_path(value)


class ListDirectoryArguments(SchemaModel):
    path: str = Field(default="", max_length=4096)
    recursive: bool = False
    max_entries: int = Field(default=256, ge=1, le=10_000)

    @field_validator("path")
    @classmethod
    def path_is_secure(cls, value: str) -> str:
        return _root_or_secure_path(value)


class PatchEdit(SchemaModel):
    """One whole-file edit used by an all-or-nothing patch transaction."""

    operation: Literal["create", "update", "delete"]
    path: str = Field(min_length=1, max_length=4096)
    preimage_sha256: Sha256 | None = None
    content: str | None = Field(default=None, max_length=MAX_TOOL_TEXT_BYTES)

    @field_validator("path")
    @classmethod
    def path_is_secure(cls, value: str) -> str:
        return _secure_path(value)

    @field_validator("content")
    @classmethod
    def content_is_bounded_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if "\x00" in value:
            raise ValueError("patch content must not contain NUL")
        if len(value.encode("utf-8")) > MAX_TOOL_TEXT_BYTES:
            raise ValueError("patch content exceeds the 16 MiB UTF-8 limit")
        return value

    @model_validator(mode="after")
    def operation_has_required_evidence(self) -> "PatchEdit":
        if self.operation == "create":
            if self.preimage_sha256 is not None:
                raise ValueError("create edit must have an absent preimage")
            if self.content is None:
                raise ValueError("create edit requires content")
        elif self.operation == "update":
            if self.preimage_sha256 is None:
                raise ValueError("update edit requires preimage_sha256")
            if self.content is None:
                raise ValueError("update edit requires content")
        else:
            if self.preimage_sha256 is None:
                raise ValueError("delete edit requires preimage_sha256")
            if self.content is not None:
                raise ValueError("delete edit must not include content")
        return self


class ApplyPatchArguments(SchemaModel):
    expected_source_hash: Sha256
    edits: tuple[PatchEdit, ...] = Field(min_length=1, max_length=128)

    @model_validator(mode="after")
    def edit_paths_are_unique_and_compatible(self) -> "ApplyPatchArguments":
        try:
            validate_path_set(tuple(edit.path for edit in self.edits))
        except PathSecurityError as exc:
            raise ValueError(str(exc)) from exc
        total = sum(
            len(edit.content.encode("utf-8"))
            for edit in self.edits
            if edit.content is not None
        )
        if total > MAX_TOOL_TEXT_BYTES:
            raise ValueError("combined patch content exceeds the 16 MiB UTF-8 limit")
        return self


class GitDiffArguments(SchemaModel):
    paths: tuple[str, ...] = Field(default=(), max_length=256)
    max_bytes: int = Field(default=256 * 1024, ge=1, le=1024 * 1024)

    @field_validator("paths")
    @classmethod
    def paths_are_secure(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        try:
            return validate_path_set(value, allow_ancestors=True)
        except PathSecurityError as exc:
            raise ValueError(str(exc)) from exc


class GitStatusArguments(SchemaModel):
    include_untracked: Literal[True] = True


class RunCheckArguments(SchemaModel):
    command_id: ShortText

    @field_validator("command_id")
    @classmethod
    def command_id_is_stable(cls, value: str) -> str:
        return validate_check_id(value)


ToolArguments: TypeAlias = (
    ReadFileArguments
    | SearchCodeArguments
    | ListDirectoryArguments
    | ApplyPatchArguments
    | GitDiffArguments
    | GitStatusArguments
    | RunCheckArguments
)


@dataclass(slots=True)
class ToolSession:
    """Conductor-owned capabilities and mutable tree hash for one attempt."""

    operation_id: UUID
    session_id: UUID
    attempt_id: UUID
    source_revision: str
    current_source_hash: str
    workspace_root: Path
    baseline_manifest: SnapshotManifest
    write_scope: tuple[str, ...]
    allowed_check_ids: tuple[str, ...]
    check_manifest: PythonProfile
    check_registry: Mapping[str, TrustedCheck] = field(init=False, repr=False)
    mutation_lock: threading.RLock = field(
        init=False, default_factory=threading.RLock, repr=False
    )
    operation_lock: threading.Lock = field(
        init=False, default_factory=threading.Lock, repr=False
    )

    def __post_init__(self) -> None:
        for name, identifier in (
            ("operation_id", self.operation_id),
            ("session_id", self.session_id),
            ("attempt_id", self.attempt_id),
        ):
            if not isinstance(identifier, UUID) or identifier.version != 4:
                raise ValueError(f"{name} must be a UUID4")
        if not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", self.source_revision):
            raise ValueError("source_revision must be a lowercase Git object ID")
        self._validate_source_hash(self.current_source_hash)
        root = Path(self.workspace_root)
        if not root.is_absolute() or ".." in root.parts:
            raise ValueError("workspace_root must be absolute and traversal-free")
        self.workspace_root = root
        if self.baseline_manifest.attempt_id != self.attempt_id:
            raise ValueError("baseline manifest belongs to another attempt")
        if self.baseline_manifest.operation_id != self.operation_id:
            raise ValueError("baseline manifest belongs to another operation")
        if self.baseline_manifest.source_revision != self.source_revision:
            raise ValueError("baseline manifest source revision does not match session")
        try:
            scopes = validate_path_set(self.write_scope, allow_ancestors=True)
        except PathSecurityError as exc:
            raise ValueError(str(exc)) from exc
        if not scopes:
            raise ValueError("write_scope must not be empty")
        self.write_scope = scopes

        allowed: list[str] = []
        for command_id in self.allowed_check_ids:
            allowed.append(validate_check_id(command_id))
        if len(allowed) != len(set(allowed)):
            raise ValueError("allowed_check_ids must not contain duplicates")
        registry = {check.command_id: check for check in self.check_manifest.checks}
        unknown = set(allowed) - set(registry)
        if unknown:
            raise ValueError(
                "task allows command IDs absent from the trusted profile: "
                + ", ".join(sorted(unknown))
            )
        self.allowed_check_ids = tuple(allowed)
        self.check_registry = MappingProxyType(registry)

    @staticmethod
    def _validate_source_hash(value: str) -> str:
        if not re.fullmatch(r"[0-9a-f]{64}", value):
            raise ValueError("current source hash must be a lowercase SHA-256")
        return value

    @property
    def source_hash(self) -> str:
        """Compatibility alias for the current mutable source hash."""

        return self.current_source_hash

    def require_source_hash(self, expected: str) -> None:
        self._validate_source_hash(expected)
        if self.current_source_hash != expected:
            raise ValueError("tool request source hash is stale")

    def advance_source_hash(self, *, expected: str, replacement: str) -> None:
        self.require_source_hash(expected)
        self.current_source_hash = self._validate_source_hash(replacement)

    def resolve_check(self, command_id: str) -> TrustedCheck:
        validate_check_id(command_id)
        if command_id not in self.allowed_check_ids:
            raise ValueError("check ID is not allowed by the task validation policy")
        return self.check_registry[command_id]
