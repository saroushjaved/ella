"""Trusted, non-executing verification descriptors for Python projects.

The profile maps stable command IDs to fixed argv vectors.  It deliberately
contains no subprocess code; M6 supplies the isolated execution backend.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Annotated, Iterable, Literal

from pydantic import Field, StringConstraints, field_validator, model_validator

from localforge.domain._base import SchemaModel, Sha256, ShortText
from localforge.errors import PathSecurityError
from localforge.security.paths import validate_relative_path


CHECK_ID_PATTERN = re.compile(r"^[a-z][a-z0-9_.-]{0,63}$")
DEFAULT_OUTPUT_LIMIT_BYTES = 1024 * 1024

CheckArgument = Annotated[
    str,
    StringConstraints(strict=True, min_length=1, max_length=4096),
]
EnvironmentName = Annotated[
    str,
    StringConstraints(strict=True, pattern=r"^[A-Z_][A-Z0-9_]{0,127}$"),
]


def validate_check_id(value: str) -> str:
    if not CHECK_ID_PATTERN.fullmatch(value):
        raise ValueError("command_id must be a lowercase stable identifier")
    return value


def _canonical_hash(document: object) -> str:
    encoded = json.dumps(
        document,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class TrustedCheck(SchemaModel):
    """One fixed check selected by ID, never by model-supplied command text."""

    command_id: ShortText
    category: Literal["syntax", "unit", "lint", "typecheck", "integration", "task"]
    executable: Literal["python", "ruff"]
    argv: tuple[CheckArgument, ...] = Field(min_length=1, max_length=64)
    working_directory: str = Field(default=".", min_length=1, max_length=4096)
    environment_allowlist: tuple[EnvironmentName, ...] = Field(default=(), max_length=64)
    network_enabled: Literal[False] = False
    timeout_seconds: int = Field(default=900, ge=1, le=86_400)
    max_stdout_bytes: int = Field(default=DEFAULT_OUTPUT_LIMIT_BYTES, ge=1, le=32 * 1024 * 1024)
    max_stderr_bytes: int = Field(default=DEFAULT_OUTPUT_LIMIT_BYTES, ge=1, le=32 * 1024 * 1024)
    required: bool = True

    @field_validator("command_id")
    @classmethod
    def command_id_is_stable(cls, value: str) -> str:
        return validate_check_id(value)

    @field_validator("argv")
    @classmethod
    def arguments_are_plain_argv(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if any("\x00" in argument for argument in value):
            raise ValueError("check arguments must not contain NUL")
        return value

    @field_validator("working_directory")
    @classmethod
    def working_directory_is_relative(cls, value: str) -> str:
        if value == ".":
            return value
        try:
            return validate_relative_path(value)
        except PathSecurityError as exc:
            raise ValueError(str(exc)) from exc

    @field_validator("environment_allowlist")
    @classmethod
    def environment_names_are_unique(
        cls, value: tuple[str, ...]
    ) -> tuple[str, ...]:
        if len(value) != len(set(value)):
            raise ValueError("environment_allowlist must not contain duplicates")
        return value


class PythonProfileConfig(SchemaModel):
    """Conductor-owned options for the bounded V0.1 Python profile."""

    include_typecheck: bool = False
    include_integration: bool = False
    task_checks: tuple[TrustedCheck, ...] = Field(default=(), max_length=64)

    @model_validator(mode="after")
    def task_checks_are_explicit(self) -> "PythonProfileConfig":
        identifiers: set[str] = set()
        for check in self.task_checks:
            if check.category != "task":
                raise ValueError("configured task checks must use category='task'")
            if not check.command_id.startswith("task."):
                raise ValueError("configured task check IDs must start with 'task.'")
            if check.command_id in identifiers:
                raise ValueError("configured task check IDs must be unique")
            identifiers.add(check.command_id)
        return self


class PythonProfile(SchemaModel):
    """Canonical trusted-check manifest consumed by the tool broker and M6."""

    profile: Literal["python"] = "python"
    policy_version: Literal["v1"] = "v1"
    checks: tuple[TrustedCheck, ...] = Field(min_length=3, max_length=69)
    manifest_hash: Sha256
    policy_hash: Sha256

    @field_validator("checks")
    @classmethod
    def checks_are_canonically_ordered(
        cls, value: tuple[TrustedCheck, ...]
    ) -> tuple[TrustedCheck, ...]:
        identifiers = tuple(check.command_id for check in value)
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("trusted check command IDs must be unique")
        if identifiers != tuple(sorted(identifiers, key=lambda item: item.encode("utf-8"))):
            raise ValueError("trusted checks must be sorted by UTF-8 command ID")
        return value

    @model_validator(mode="after")
    def hashes_bind_manifest(self) -> "PythonProfile":
        manifest_document = self.model_dump(
            mode="json", exclude={"manifest_hash", "policy_hash"}
        )
        expected_manifest = _canonical_hash(manifest_document)
        if self.manifest_hash != expected_manifest:
            raise ValueError("Python profile manifest_hash does not match its checks")
        expected_policy = _canonical_hash(
            {
                "domain": "localforge-python-check-policy-v1",
                "manifest_hash": expected_manifest,
            }
        )
        if self.policy_hash != expected_policy:
            raise ValueError("Python profile policy_hash does not match its manifest")
        return self

    @property
    def command_ids(self) -> tuple[str, ...]:
        return tuple(check.command_id for check in self.checks)

    def get_check(self, command_id: str) -> TrustedCheck | None:
        validate_check_id(command_id)
        return next(
            (check for check in self.checks if check.command_id == command_id),
            None,
        )


def _base_checks() -> tuple[TrustedCheck, ...]:
    environment = ("PYTHONHASHSEED", "PYTHONUTF8")
    return (
        TrustedCheck(
            command_id="compileall",
            category="syntax",
            executable="python",
            argv=("-m", "compileall", "-q", "."),
            environment_allowlist=environment,
            timeout_seconds=120,
        ),
        TrustedCheck(
            command_id="pytest",
            category="unit",
            executable="python",
            argv=("-m", "pytest", "-q"),
            environment_allowlist=environment,
        ),
        TrustedCheck(
            command_id="ruff",
            category="lint",
            executable="ruff",
            argv=("check", "."),
            environment_allowlist=environment,
            timeout_seconds=300,
        ),
    )


def build_python_profile(
    config: PythonProfileConfig | None = None,
    *,
    task_checks: Iterable[TrustedCheck] | None = None,
) -> PythonProfile:
    """Build a deterministic manifest; no descriptor is executed here.

    ``task_checks`` is a convenience for conductor-owned call sites.  It is
    mutually exclusive with ``config.task_checks`` so one source of trusted
    configuration always wins.
    """

    effective = config or PythonProfileConfig()
    supplied_task_checks = tuple(task_checks or ())
    if supplied_task_checks and effective.task_checks:
        raise ValueError("task checks must be supplied through only one input")
    if supplied_task_checks:
        effective = effective.model_copy(update={"task_checks": supplied_task_checks})
        # model_copy does not revalidate updates in Pydantic; close that gap.
        effective = PythonProfileConfig.model_validate(effective.model_dump())

    checks = list(_base_checks())
    environment = ("PYTHONHASHSEED", "PYTHONUTF8")
    if effective.include_typecheck:
        checks.append(
            TrustedCheck(
                command_id="typecheck",
                category="typecheck",
                executable="python",
                argv=("-m", "mypy", "."),
                environment_allowlist=environment,
                timeout_seconds=600,
            )
        )
    if effective.include_integration:
        checks.append(
            TrustedCheck(
                command_id="integration",
                category="integration",
                executable="python",
                argv=("-m", "pytest", "-q", "-m", "integration"),
                environment_allowlist=environment,
                timeout_seconds=1800,
            )
        )
    checks.extend(effective.task_checks)
    ordered = tuple(sorted(checks, key=lambda item: item.command_id.encode("utf-8")))
    manifest_document: dict[str, object] = {
        "schema_version": 1,
        "profile": "python",
        "policy_version": "v1",
        "checks": [check.model_dump(mode="json") for check in ordered],
    }
    manifest_hash = _canonical_hash(manifest_document)
    policy_hash = _canonical_hash(
        {
            "domain": "localforge-python-check-policy-v1",
            "manifest_hash": manifest_hash,
        }
    )
    return PythonProfile(
        checks=ordered,
        manifest_hash=manifest_hash,
        policy_hash=policy_hash,
    )
