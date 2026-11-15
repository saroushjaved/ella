"""Export deterministic M5 inference, action, and agent contracts."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import sys
from pathlib import Path

import localforge.agents as agent_api
import localforge.models as model_api
from localforge.agents import (
    PLANNER_PROMPT_VERSION,
    REVIEWER_PROMPT_VERSION,
    WORKER_PROMPT_VERSION,
)
from localforge.models import (
    CompletionAction,
    ModelExchangeAudit,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    PlanAction,
    PlanTaskDraft,
    ProviderHealth,
    ReviewAction,
    ToolAction,
    plan_action_schema,
    review_action_schema,
    worker_action_schema,
)

MODELS = (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    ProviderHealth,
    ToolAction,
    CompletionAction,
    ReviewAction,
    PlanTaskDraft,
    PlanAction,
    ModelExchangeAudit,
)

PUBLIC_API = {
    "agents": ("Planner", "Reviewer", "ToolBroker", "WorkerSession"),
    "models": (
        "CancellationToken",
        "InferenceProvider",
        "LlamaCppEndpoint",
        "OpenAICompatibleProvider",
        "ScriptedInferenceProvider",
        "parse_plan_action",
        "parse_review_action",
        "parse_worker_action",
    ),
}


def canonical_bytes(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def write_json_atomic(path: Path, document: object) -> None:
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(
            json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False)
            + "\n"
        )
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def _validate_public_api() -> None:
    modules = {"agents": agent_api, "models": model_api}
    for package, expected_names in PUBLIC_API.items():
        module = modules[package]
        missing = set(expected_names) - set(module.__all__)
        if missing:
            raise RuntimeError(f"localforge.{package} omits public M5 names: {sorted(missing)}")
        for name in expected_names:
            if not hasattr(module, name):
                raise RuntimeError(f"localforge.{package}.{name} is unavailable")


def _assert_closed_object_schemas(value: object, path: str = "$") -> None:
    if isinstance(value, dict):
        generic_tool_arguments = path.endswith(
            ".$defs.ToolAction.properties.arguments"
        )
        if (
            value.get("type") == "object"
            and value.get("additionalProperties") is not False
            and not generic_tool_arguments
        ):
            raise RuntimeError(f"structured action object remains open at {path}")
        for key, child in value.items():
            _assert_closed_object_schemas(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            _assert_closed_object_schemas(child, f"{path}[{index}]")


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

    action_schemas = {
        "worker": worker_action_schema(),
        "reviewer": review_action_schema(),
        "planner": plan_action_schema(),
    }
    for schema in action_schemas.values():
        _assert_closed_object_schemas(schema)

    document = {
        "schema_version": 1,
        "milestone": "M5",
        "python": {
            "version": platform.python_version(),
            "implementation": platform.python_implementation(),
            "executable": sys.executable,
        },
        "prompt_versions": {
            "worker": WORKER_PROMPT_VERSION,
            "reviewer": REVIEWER_PROMPT_VERSION,
            "planner": PLANNER_PROMPT_VERSION,
        },
        "public_api": {package: list(names) for package, names in sorted(PUBLIC_API.items())},
        "action_schemas": action_schemas,
        "schemas": model_schemas,
    }
    document["action_schema_hash"] = hashlib.sha256(canonical_bytes(action_schemas)).hexdigest()
    document["contract_hash"] = hashlib.sha256(canonical_bytes(document)).hexdigest()
    write_json_atomic(output, document)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
