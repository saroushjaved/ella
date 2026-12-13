from __future__ import annotations

import json
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from localforge.domain.project import (
    Project,
    ProjectProfile,
    ProjectStatus,
    SupervisorPolicySnapshot,
)
from localforge.errors import SerializationError, UnsupportedSchemaVersionError
from localforge.serialization import canonical_json_bytes, canonical_sha256, parse_json_model

SHA1 = "a" * 40
SHA256 = "b" * 64
NOW = datetime(2026, 9, 16, tzinfo=timezone.utc)


def make_project() -> Project:
    return Project(
        id=uuid4(),
        objective="Build the deterministic conductor",
        repository_path="D:/work/project",
        profile=ProjectProfile.PYTHON_CLI,
        initial_sha=SHA1,
        integration_ref="refs/localforge/integration",
        integration_tip=SHA1,
        plan_version=1,
        architecture_hash=SHA256,
        policy_snapshot={"network": False, "commands": ["pytest"]},
        supervisor_policy=SupervisorPolicySnapshot(
            enabled=True,
            automatic=True,
            max_calls_per_project=6,
            max_input_tokens_per_call=20_000,
            max_output_tokens_per_call=3_000,
            max_project_cost_usd=3.0,
        ),
        status=ProjectStatus.READY,
        version=0,
        created_at=NOW,
        updated_at=NOW,
    )


def test_canonical_json_is_stable_and_round_trips() -> None:
    project = make_project()
    encoded = canonical_json_bytes(project)
    decoded = parse_json_model(encoded, Project)

    assert decoded == project
    assert canonical_json_bytes(decoded) == encoded
    assert canonical_sha256(decoded) == canonical_sha256(project)
    assert encoded.startswith(b'{"architecture_hash"')


def test_parser_rejects_unknown_version_and_extra_fields() -> None:
    document = json.loads(canonical_json_bytes(make_project()))
    document["schema_version"] = 2
    with pytest.raises(UnsupportedSchemaVersionError):
        parse_json_model(json.dumps(document), Project)

    document["schema_version"] = 1
    document["surprise"] = True
    with pytest.raises(SerializationError, match="extra"):
        parse_json_model(json.dumps(document), Project)


@pytest.mark.parametrize("payload", ["[]", "null", "{broken"])
def test_parser_rejects_non_documents(payload: str) -> None:
    with pytest.raises(SerializationError):
        parse_json_model(payload, Project)


def test_models_and_hash_fields_are_immutable() -> None:
    project = make_project()
    with pytest.raises(ValidationError):
        project.architecture_hash = "c" * 64  # type: ignore[misc]
