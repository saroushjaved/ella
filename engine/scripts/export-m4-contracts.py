"""Export deterministic M4 context, tool, and Python-profile contracts."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import sys
from pathlib import Path

import localforge.context as context_api
import localforge.profiles as profile_api
import localforge.tools as tool_api
from localforge.context import (
    DEFAULT_CONTEXT_WINDOW,
    DEFAULT_INPUT_TOKEN_LIMIT,
    DEFAULT_OUTPUT_TOKEN_LIMIT,
    DEFAULT_SAFETY_MARGIN,
    ContextBudget,
)
from localforge.domain.execution import ContextBundle
from localforge.profiles import (
    PythonProfile,
    PythonProfileConfig,
    TrustedCheck,
    build_python_profile,
)
from localforge.tools import (
    ApplyPatchArguments,
    CheckDispatchRequest,
    GitDiffArguments,
    GitStatusArguments,
    ListDirectoryArguments,
    ReadFileArguments,
    RunCheckArguments,
    SearchCodeArguments,
    ToolRegistry,
    ToolRequest,
    ToolResult,
    ToolSchema,
)


MODELS = (
    ContextBudget,
    ContextBundle,
    TrustedCheck,
    PythonProfileConfig,
    PythonProfile,
    ToolRequest,
    ToolResult,
    ReadFileArguments,
    SearchCodeArguments,
    ListDirectoryArguments,
    ApplyPatchArguments,
    GitDiffArguments,
    GitStatusArguments,
    RunCheckArguments,
    ToolSchema,
    CheckDispatchRequest,
)

EXPECTED_TOOL_NAMES = (
    "read_file",
    "search_code",
    "list_directory",
    "apply_patch",
    "git_diff",
    "git_status",
    "run_check",
)

PUBLIC_API = {
    "context": (
        "ContextBudget",
        "ContextProvider",
        "PythonSymbolIndex",
    ),
    "profiles": (
        "PythonProfile",
        "PythonProfileConfig",
        "TrustedCheck",
        "build_python_profile",
    ),
    "tools": (
        "CheckDispatcher",
        "CheckDispatchRequest",
        "PatchApplier",
        "PatchOutcome",
        "ToolExecutor",
        "ToolRegistry",
        "ToolRequest",
        "ToolResult",
    ),
}


def canonical_bytes(value: object) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def write_json_atomic(path: Path, document: object) -> None:
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(
            json.dumps(
                document,
                indent=2,
                sort_keys=True,
                ensure_ascii=False,
                allow_nan=False,
            )
            + "\n"
        )
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def _validate_public_api() -> None:
    modules = {
        "context": context_api,
        "profiles": profile_api,
        "tools": tool_api,
    }
    for package, expected_names in PUBLIC_API.items():
        module = modules[package]
        exported = set(module.__all__)
        missing = set(expected_names) - exported
        if missing:
            raise RuntimeError(
                f"localforge.{package} omits public M4 names: {sorted(missing)}"
            )
        for name in expected_names:
            if not hasattr(module, name):
                raise RuntimeError(f"localforge.{package}.{name} is unavailable")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)

    _validate_public_api()
    model_schemas = {model.__name__: model.model_json_schema() for model in MODELS}
    for name, schema in model_schemas.items():
        if schema.get("additionalProperties") is not False:
            raise RuntimeError(f"{name} does not reject unknown fields")
        schema_version = schema.get("properties", {}).get("schema_version", {})
        if schema_version.get("const") != 1:
            raise RuntimeError(f"{name} is missing schema_version=1")

    registry = ToolRegistry()
    if registry.names != EXPECTED_TOOL_NAMES:
        raise RuntimeError("M4 tool registry does not match the approved seven tools")
    tool_schemas = [schema.model_dump(mode="json") for schema in registry.schemas()]
    if any(
        schema["arguments_schema"].get("additionalProperties") is not False
        for schema in tool_schemas
    ):
        raise RuntimeError("one or more tool argument schemas accept unknown fields")
    forbidden = {"command", "shell", "shell_command"}
    run_check_schema = next(
        schema["arguments_schema"]
        for schema in tool_schemas
        if schema["name"] == "run_check"
    )
    run_check_properties = set(run_check_schema.get("properties", {}))
    if forbidden & run_check_properties or "command_id" not in run_check_properties:
        raise RuntimeError("run_check schema accepts command text or omits command_id")

    profile = build_python_profile()
    budget = ContextBudget()
    if (
        DEFAULT_INPUT_TOKEN_LIMIT
        + DEFAULT_OUTPUT_TOKEN_LIMIT
        + DEFAULT_SAFETY_MARGIN
        != DEFAULT_CONTEXT_WINDOW
    ):
        raise RuntimeError("default context partition does not fit its context window")

    document = {
        "schema_version": 1,
        "milestone": "M4",
        "python": {
            "version": platform.python_version(),
            "implementation": platform.python_implementation(),
            "executable": sys.executable,
        },
        "context_budget": {
            "context_window": DEFAULT_CONTEXT_WINDOW,
            "input_limit": DEFAULT_INPUT_TOKEN_LIMIT,
            "output_limit": DEFAULT_OUTPUT_TOKEN_LIMIT,
            "safety_margin": DEFAULT_SAFETY_MARGIN,
            "default": budget.model_dump(mode="json"),
        },
        "public_api": {
            package: list(names) for package, names in sorted(PUBLIC_API.items())
        },
        "python_profile": profile.model_dump(mode="json"),
        "tool_registry": {
            "names": list(registry.names),
            "schema_hash": registry.schema_hash(),
            "schema_bytes_sha256": hashlib.sha256(registry.schema_bytes()).hexdigest(),
            "schemas": tool_schemas,
        },
        "schemas": model_schemas,
    }
    document["contract_hash"] = hashlib.sha256(canonical_bytes(document)).hexdigest()
    write_json_atomic(output, document)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
