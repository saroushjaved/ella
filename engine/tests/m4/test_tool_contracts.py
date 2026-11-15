from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from types import MappingProxyType
from uuid import uuid4

import pytest
from pydantic import ValidationError

from localforge.profiles.python import build_python_profile
from localforge.repository.exchange import SnapshotEntry, build_snapshot_manifest
from localforge.tools.contracts import (
    ApplyPatchArguments,
    PatchEdit,
    RunCheckArguments,
    ToolRequest,
    ToolResult,
    ToolSession,
)
from localforge.tools.registry import ToolRegistry


SHA1 = "1" * 40
SHA_A = "a" * 64
SHA_B = "b" * 64
NOW = datetime(2026, 9, 20, tzinfo=timezone.utc)


def _request(name: str, arguments: dict, *, call_id=None) -> ToolRequest:
    return ToolRequest(
        call_id=call_id or uuid4(),
        operation_id=uuid4(),
        session_id=uuid4(),
        attempt_id=uuid4(),
        source_hash=SHA_A,
        name=name,  # type: ignore[arg-type]
        arguments=arguments,
    )


def test_outer_request_is_exact_and_registry_parses_strict_arguments() -> None:
    registry = ToolRegistry()
    call_id = uuid4()
    request = _request("run_check", {"command_id": "pytest"}, call_id=call_id)

    assert registry.names == (
        "read_file",
        "search_code",
        "list_directory",
        "apply_patch",
        "git_diff",
        "git_status",
        "run_check",
    )
    assert registry.parse(request) == RunCheckArguments(command_id="pytest")

    with pytest.raises(ValidationError):
        _request("run_shell", {}, call_id=call_id)
    with pytest.raises(ValidationError):
        ToolRequest(call_id=call_id, name="git_status", arguments={})
    with pytest.raises(ValidationError, match="extra"):
        registry.parse(
            _request(
                "run_check",
                {"command_id": "pytest", "shell": "pytest -q"},
                call_id=call_id,
            )
        )
    with pytest.raises(ValidationError, match="extra"):
        registry.parse(
            _request(
                "run_check",
                {"command_id": "pytest", "argv": ["-q"]},
                call_id=call_id,
            )
        )


def test_patch_edits_are_whole_file_hash_bound_and_canonical() -> None:
    create = PatchEdit(operation="create", path="src/new.py", content="print('new')\n")
    update = PatchEdit(
        operation="update",
        path="src/app.py",
        preimage_sha256=SHA_A,
        content="print('updated')\n",
    )
    delete = PatchEdit(
        operation="delete",
        path="src/old.py",
        preimage_sha256=SHA_B,
    )
    arguments = ApplyPatchArguments(
        expected_source_hash=SHA_A,
        edits=(create, update, delete),
    )

    assert tuple(edit.operation for edit in arguments.edits) == (
        "create",
        "update",
        "delete",
    )
    parsed = ToolRegistry().parse(
        _request(
            "apply_patch",
            {
                "expected_source_hash": SHA_A,
                "edits": [
                    {
                        "operation": "update",
                        "path": "src/app.py",
                        "preimage_sha256": SHA_A,
                        "content": "print('json')\n",
                    }
                ],
            },
        )
    )
    assert isinstance(parsed, ApplyPatchArguments)
    assert parsed.edits[0].path == "src/app.py"
    with pytest.raises(ValidationError, match="absent preimage"):
        PatchEdit(
            operation="create",
            path="new.py",
            preimage_sha256=SHA_A,
            content="x",
        )
    with pytest.raises(ValidationError, match="requires preimage"):
        PatchEdit(operation="update", path="app.py", content="x")
    with pytest.raises(ValidationError, match="must not include content"):
        PatchEdit(
            operation="delete",
            path="app.py",
            preimage_sha256=SHA_A,
            content="x",
        )
    with pytest.raises(ValidationError):
        PatchEdit(operation="create", path="../escape.py", content="x")
    with pytest.raises(ValidationError, match="collision"):
        ApplyPatchArguments(
            expected_source_hash=SHA_A,
            edits=(
                PatchEdit(operation="create", path="A.py", content="x"),
                PatchEdit(operation="create", path="a.py", content="y"),
            ),
        )


def test_public_contracts_are_frozen_and_results_have_consistent_outcomes() -> None:
    request = _request("git_status", {})
    with pytest.raises(ValidationError):
        request.name = "run_check"  # type: ignore[misc]

    success = ToolResult(call_id=request.call_id, ok=True, value={"clean": True}, duration_ms=1)
    assert success.error_class is None
    with pytest.raises(ValidationError, match="must not include"):
        ToolResult(
            call_id=request.call_id,
            ok=True,
            error_class="UnexpectedError",
            duration_ms=1,
        )
    with pytest.raises(ValidationError, match="requires error_class"):
        ToolResult(call_id=request.call_id, ok=False, duration_ms=1)


def test_registry_schemas_are_provider_neutral_and_byte_stable() -> None:
    first = ToolRegistry()
    second = ToolRegistry()

    assert first.schemas() == second.schemas()
    assert first.schema_bytes() == second.schema_bytes()
    assert first.schema_hash() == second.schema_hash()
    assert len(first.schemas()) == 7
    assert tuple(schema.name for schema in first.schemas()) == first.names
    encoded = first.schema_bytes()
    assert b'"arguments_schema"' in encoded
    assert b'"command_id"' in encoded
    assert b'"shell"' not in encoded
    assert b'"provider"' not in encoded
    first.schemas()[0].arguments_schema["tampered"] = True
    assert first.schema_bytes() == encoded


def _baseline(tmp_path: Path, *, attempt_id, operation_id):
    entry = SnapshotEntry(path="src/app.py", sha256=SHA_A, byte_length=1)
    return build_snapshot_manifest(
        operation_id=operation_id,
        project_id=uuid4(),
        task_id=uuid4(),
        attempt_id=attempt_id,
        source_revision=SHA1,
        root_path=tmp_path,
        entries=(entry,),
        created_at=NOW,
    )


def test_tool_session_binds_attempt_scope_hash_and_trusted_checks(tmp_path: Path) -> None:
    operation_id = uuid4()
    attempt_id = uuid4()
    baseline = _baseline(tmp_path, attempt_id=attempt_id, operation_id=operation_id)
    profile = build_python_profile()
    session = ToolSession(
        operation_id=operation_id,
        session_id=uuid4(),
        attempt_id=attempt_id,
        source_revision=SHA1,
        current_source_hash=baseline.manifest_hash,
        workspace_root=(tmp_path / "workspace").resolve(),
        baseline_manifest=baseline,
        write_scope=("src", "tests"),
        allowed_check_ids=("compileall", "pytest"),
        check_manifest=profile,
    )

    assert session.source_hash == baseline.manifest_hash
    assert session.resolve_check("pytest").argv == ("-m", "pytest", "-q")
    assert isinstance(session.check_registry, MappingProxyType)
    with pytest.raises(TypeError):
        session.check_registry["extra"] = profile.checks[0]  # type: ignore[index]
    with pytest.raises(ValueError, match="not allowed"):
        session.resolve_check("ruff")

    session.advance_source_hash(expected=baseline.manifest_hash, replacement=SHA_B)
    assert session.current_source_hash == SHA_B
    with pytest.raises(ValueError, match="stale"):
        session.advance_source_hash(expected=baseline.manifest_hash, replacement=SHA_A)


def test_tool_session_rejects_cross_attempt_unsafe_scope_and_unknown_checks(
    tmp_path: Path,
) -> None:
    operation_id = uuid4()
    baseline = _baseline(
        tmp_path,
        attempt_id=uuid4(),
        operation_id=operation_id,
    )
    base = dict(
        operation_id=operation_id,
        session_id=uuid4(),
        attempt_id=baseline.attempt_id,
        source_revision=SHA1,
        current_source_hash=baseline.manifest_hash,
        workspace_root=(tmp_path / "workspace").resolve(),
        baseline_manifest=baseline,
        write_scope=("src",),
        allowed_check_ids=("pytest",),
        check_manifest=build_python_profile(),
    )

    with pytest.raises(ValueError, match="another attempt"):
        ToolSession(**{**base, "attempt_id": uuid4()})
    with pytest.raises(ValueError):
        ToolSession(**{**base, "write_scope": (".git",)})
    with pytest.raises(ValueError, match="absent from"):
        ToolSession(**{**base, "allowed_check_ids": ("task.unknown",)})
