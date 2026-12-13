"""Export the stable M1 JSON schemas for validation and review."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from localforge.config import Settings
from localforge.domain.attempt import Attempt
from localforge.domain.execution import ContextBundle, VerificationResult
from localforge.domain.project import Project
from localforge.domain.supervisor import EscalationPacket, SupervisorDecision
from localforge.domain.task import Task

MODELS = (
    Settings,
    Project,
    Task,
    Attempt,
    ContextBundle,
    VerificationResult,
    EscalationPacket,
    SupervisorDecision,
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    schemas = {model.__name__: model.model_json_schema() for model in MODELS}
    for name, schema in schemas.items():
        if schema.get("additionalProperties") is not False:
            raise RuntimeError(f"{name} does not reject unknown fields")
        version = schema.get("properties", {}).get("schema_version", {})
        if version.get("const") != 1:
            raise RuntimeError(f"{name} is missing schema_version=1")
    document = {"schema_version": 1, "models": schemas}
    args.output.write_text(
        json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
