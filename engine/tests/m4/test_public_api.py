from __future__ import annotations

import localforge.context as context_api
import localforge.profiles as profile_api
import localforge.tools as tool_api
from localforge.context import ContextBudget, ContextProvider, PythonSymbolIndex
from localforge.profiles import PythonProfile, TrustedCheck, build_python_profile
from localforge.tools import (
    CheckDispatcher,
    CheckDispatchRequest,
    PatchApplier,
    PatchOutcome,
    ToolExecutor,
    ToolRegistry,
)


def test_m4_major_types_are_available_from_public_packages() -> None:
    assert ContextBudget is context_api.ContextBudget
    assert ContextProvider is context_api.ContextProvider
    assert PythonSymbolIndex is context_api.PythonSymbolIndex
    assert PythonProfile is profile_api.PythonProfile
    assert TrustedCheck is profile_api.TrustedCheck
    assert build_python_profile is profile_api.build_python_profile
    assert ToolExecutor is tool_api.ToolExecutor
    assert PatchApplier is tool_api.PatchApplier
    assert PatchOutcome is tool_api.PatchOutcome
    assert CheckDispatcher is tool_api.CheckDispatcher
    assert CheckDispatchRequest is tool_api.CheckDispatchRequest

    registry = ToolRegistry()
    assert registry.names == (
        "read_file",
        "search_code",
        "list_directory",
        "apply_patch",
        "git_diff",
        "git_status",
        "run_check",
    )
    assert isinstance(ToolExecutor().patch_applier, PatchApplier)
    assert build_python_profile().command_ids == ("compileall", "pytest", "ruff")


def test_public_all_lists_cover_the_m4_contract_surface() -> None:
    assert {
        "ContextBudget",
        "ContextProvider",
        "PythonSymbolIndex",
    }.issubset(context_api.__all__)
    assert {
        "PythonProfile",
        "TrustedCheck",
        "build_python_profile",
    }.issubset(profile_api.__all__)
    assert {
        "CheckDispatcher",
        "CheckDispatchRequest",
        "PatchApplier",
        "PatchOutcome",
        "ToolExecutor",
        "ToolRegistry",
    }.issubset(tool_api.__all__)
