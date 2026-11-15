from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from localforge.profiles.python import (
    PythonProfile,
    PythonProfileConfig,
    TrustedCheck,
    build_python_profile,
)


def test_default_python_profile_is_fixed_hash_bound_and_nonexecuting() -> None:
    first = build_python_profile()
    second = build_python_profile()

    assert first == second
    assert first.command_ids == ("compileall", "pytest", "ruff")
    assert first.manifest_hash == second.manifest_hash
    assert first.policy_hash == second.policy_hash
    assert all(check.network_enabled is False for check in first.checks)
    assert first.get_check("compileall").argv == ("-m", "compileall", "-q", ".")
    assert first.get_check("pytest").executable == "python"
    assert first.get_check("ruff").argv == ("check", ".")

    raw = first.model_dump(mode="json")
    raw["checks"][0]["argv"][-1] = "src"
    with pytest.raises(ValidationError, match="manifest_hash"):
        PythonProfile.model_validate_json(json.dumps(raw))


def test_optional_typecheck_integration_and_task_checks_are_configuration_only() -> None:
    task_check = TrustedCheck(
        command_id="task.acceptance",
        category="task",
        executable="python",
        argv=("-m", "pytest", "-q", "tests/test_acceptance.py"),
        timeout_seconds=300,
    )
    profile = build_python_profile(
        PythonProfileConfig(
            include_typecheck=True,
            include_integration=True,
            task_checks=(task_check,),
        )
    )

    assert profile.command_ids == (
        "compileall",
        "integration",
        "pytest",
        "ruff",
        "task.acceptance",
        "typecheck",
    )
    assert profile.get_check("integration").argv == (
        "-m",
        "pytest",
        "-q",
        "-m",
        "integration",
    )
    assert profile.get_check("typecheck").argv == ("-m", "mypy", ".")


def test_profile_rejects_shells_duplicate_ids_and_untrusted_task_shape() -> None:
    with pytest.raises(ValidationError):
        TrustedCheck(
            command_id="task.shell",
            category="task",
            executable="cmd",
            argv=("/c", "pytest"),
        )
    with pytest.raises(ValidationError, match="category='task'"):
        PythonProfileConfig(
            task_checks=(
                TrustedCheck(
                    command_id="task.bad",
                    category="unit",
                    executable="python",
                    argv=("-m", "pytest"),
                ),
            )
        )
    with pytest.raises(ValidationError, match="start with"):
        PythonProfileConfig(
            task_checks=(
                TrustedCheck(
                    command_id="acceptance",
                    category="task",
                    executable="python",
                    argv=("-m", "pytest"),
                ),
            )
        )


def test_profile_round_trips_as_plain_canonical_json_data() -> None:
    profile = build_python_profile()
    encoded = json.dumps(
        profile.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
    )
    assert PythonProfile.model_validate_json(encoded) == profile
    assert "subprocess" not in encoded
