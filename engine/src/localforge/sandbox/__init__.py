"""Isolated execution contracts and Windows Sandbox backends."""

from localforge.sandbox.protocol import (
    Sandbox,
    SandboxCommandResult,
    SandboxCommandStatus,
    SandboxLimits,
    SandboxRequest,
    SandboxResult,
    await_sandbox_operation,
    build_sandbox_request,
    build_sandbox_result,
    parse_mailbox_json,
    validate_sandbox_result,
)
from localforge.sandbox.fake import ScriptedSandbox, ScriptedSandboxResult
from localforge.sandbox.staging import PreparedSandboxRun, git_tree_sha, prepare_sandbox_run
from localforge.sandbox.windows import WindowsSandbox, sandbox_config_xml

__all__ = [
    "Sandbox",
    "SandboxCommandResult",
    "SandboxCommandStatus",
    "SandboxLimits",
    "SandboxRequest",
    "SandboxResult",
    "ScriptedSandbox",
    "ScriptedSandboxResult",
    "await_sandbox_operation",
    "PreparedSandboxRun",
    "WindowsSandbox",
    "git_tree_sha",
    "prepare_sandbox_run",
    "sandbox_config_xml",
    "build_sandbox_request",
    "build_sandbox_result",
    "parse_mailbox_json",
    "validate_sandbox_result",
]
