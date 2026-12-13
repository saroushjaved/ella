"""Offline regression tests for the qualified subscription process boundary."""

from __future__ import annotations

import json
import subprocess
import tomllib
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest

from localforge.errors import SupervisorPolicyError, SupervisorProtocolError
from localforge.supervisor import codex_subscription as subscription
from localforge.supervisor._codex_diagnostics import CodexTransportFailure


@dataclass
class OfflineCodex:
    transport: subscription.CodexExecTransport
    executable: Path
    version: str
    auth_status: str = "Logged in using ChatGPT"
    calls: list[tuple[list[str], dict[str, Any]]] = field(default_factory=list)
    sent_profile: dict[str, Any] = field(default_factory=dict)


def _configuration(command: list[str]) -> dict[str, Any]:
    config: dict[str, Any] = {}
    for index, argument in enumerate(command):
        if argument == "-c":
            config.update(tomllib.loads(command[index + 1]))
    return config


@pytest.fixture
def offline_codex(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> OfflineCodex:
    executable = tmp_path / "codex.exe"
    executable.write_bytes(b"inert test fixture; never executed")
    version = "codex-cli 0.156.1"
    fixture = OfflineCodex(
        transport=subscription.CodexExecTransport(
            command=str(executable), run_root=tmp_path / "runs",
        ),
        executable=executable,
        version=version,
    )
    monkeypatch.setattr(subscription, "TOOL_ISOLATION_QUALIFIED", True)
    monkeypatch.setattr(subscription, "QUALIFIED_CODEX_BINARIES", {
        version: sha256(executable.read_bytes()).hexdigest(),
    })
    monkeypatch.setattr(subscription.shutil, "which", lambda command: str(executable))

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        fixture.calls.append((list(command), kwargs))
        if command[1:] == ["--version"]:
            return subprocess.CompletedProcess(command, 0, fixture.version + "\n", "")
        if command[1:] == ["login", "status"]:
            return subprocess.CompletedProcess(command, 0, fixture.auth_status + "\n", "")
        assert command[1:3] == ["--no-daemon", "exec"], "unexpected subprocess invocation"
        config = _configuration(command)
        schema_path = Path(command[command.index("--output-schema") + 1])
        output_path = Path(command[command.index("--output-last-message") + 1])
        catalog_path = Path(config["model_catalog_json"])
        instructions_path = Path(config["model_instructions_file"])
        fixture.sent_profile.update({
            "config": config,
            "schema": json.loads(schema_path.read_text(encoding="utf-8")),
            "catalog": catalog_path.read_bytes(),
            "instructions": instructions_path.read_text(encoding="utf-8"),
            "work": kwargs["cwd"],
            "paths": (schema_path, output_path, catalog_path, instructions_path),
        })
        output_path.write_text('{"answer":"bounded advice"}', encoding="utf-8")
        events = (
            {"type": "thread.started", "thread_id": "offline-thread"},
            {"type": "turn.started"},
            {"type": "turn.completed", "usage": {
                "input_tokens": 90, "cached_input_tokens": 10, "output_tokens": 8,
            }},
        )
        return subprocess.CompletedProcess(
            command, 0, "\n".join(json.dumps(event) for event in events), "",
        )

    monkeypatch.setattr(subscription, "run", fake_run)
    return fixture


def _send(transport: subscription.CodexExecTransport, *, model: str = "gpt-6-astra"):
    return transport.send("bounded packet", {"type": "object"}, model=model, timeout_seconds=12)


@pytest.mark.parametrize(("failure", "stage"), [
    ("exit", "process_exit"),
    ("missing", "decision_missing"),
    ("oversized", "decision_oversized"),
    ("malformed", "events_invalid"),
    ("tool", "events_invalid"),
])
def test_failure_evidence_survives_ephemeral_cleanup_without_captured_content(
    offline_codex: OfflineCodex, monkeypatch: pytest.MonkeyPatch, failure: str, stage: str,
):
    offline_codex.transport.validate_available()
    original = subscription.run
    secret = "private-source-and-token-must-not-be-recorded"

    def failed_run(command, **kwargs):
        result = original(command, **kwargs)
        output = Path(command[command.index("--output-last-message") + 1])
        result.stderr = "stream disconnected: " + secret
        if failure == "exit":
            result.returncode = 17
        elif failure == "missing":
            output.unlink()
        elif failure == "oversized":
            output.write_text(secret * 3000, encoding="utf-8")
        elif failure == "malformed":
            result.stdout = secret
        else:
            result.stdout += '\n' + json.dumps({"type": "item.completed", "item": {
                "type": "command_execution", "command": secret,
            }})
        return result

    monkeypatch.setattr(subscription, "run", failed_run)
    with pytest.raises(CodexTransportFailure) as caught:
        _send(offline_codex.transport)
    evidence = caught.value.diagnostics
    assert evidence["stage"] == stage
    assert evidence["hint"] == "stream_disconnected"
    assert evidence["returncode"] == (17 if failure == "exit" else 0)
    assert evidence["stderr_sha256"] == sha256(("stream disconnected: " + secret).encode()).hexdigest()
    assert secret not in str(evidence) and secret not in str(caught.value)
    assert not offline_codex.sent_profile["work"].exists()


def test_pinned_catalog_removes_model_forced_host_tools(tmp_path: Path):
    subscription.CodexExecTransport._profile_arguments(tmp_path)
    copied = (tmp_path / "model-catalog.json").read_bytes()
    assert sha256(copied).hexdigest() == subscription.CATALOG_SHA256
    models = json.loads(copied)["models"]
    assert len(models) == 1
    model = models[0]
    assert model["slug"] == "gpt-6-astra"
    assert model["tool_mode"] == "direct"
    assert model["multi_agent_version"] is None
    assert model["apply_patch_tool_type"] is None
    assert model["experimental_supported_tools"] == []
    assert model["supports_search_tool"] is False
    assert model["node_repl_disabled"] is True
    assert (tmp_path / "supervisor-instructions.txt").read_text(
        encoding="utf-8",
    ) == subscription._INSTRUCTIONS


def test_altered_catalog_is_rejected_before_profile_materialization(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
):
    altered = tmp_path / "altered-catalog.json"
    altered.write_bytes(subscription.CATALOG_PATH.read_bytes() + b" ")
    monkeypatch.setattr(subscription, "CATALOG_PATH", altered)
    work = tmp_path / "run"
    work.mkdir()
    with pytest.raises(SupervisorProtocolError, match="catalog integrity"):
        subscription.CodexExecTransport._profile_arguments(work)
    assert list(work.iterdir()) == []


def test_child_environment_excludes_session_tools_and_api_overrides(monkeypatch):
    inherited = {
        "OPENAI_API_KEY": "secret-api-key",
        "OPENAI_BASE_URL": "https://untrusted.invalid",
        "CODEX_API_KEY": "secret-codex-key",
        "CODEX_APP_TOOLS_PIPE_PATH": "untrusted-app-pipe",
        "CODEX_INTERNAL_ORIGINATOR_OVERRIDE": "desktop",
        "CODEX_PERMISSION_PROFILE": "inherited-profile",
        "CODEX_SESSION_ID": "parent-session",
        "CODEX_THREAD_ID": "parent-thread",
        "CODEX_MCP_NODE_PATH": "untrusted-node.exe",
        "CODEX_CONFIG_OVERRIDES": "untrusted-overrides",
        "UNRELATED_APP_SECRET": "unrelated-secret",
    }
    for name, value in inherited.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("CODEX_HOME", "C:/qualified-auth-location")
    monkeypatch.setenv("SystemRoot", "C:/Windows")
    env = subscription.CodexExecTransport._environment()
    assert not {key.upper() for key in env}.intersection(inherited)
    assert env["CODEX_HOME"] == "C:/qualified-auth-location"
    assert any(key.upper() == "SYSTEMROOT" and value == "C:/Windows"
               for key, value in env.items())


def test_send_cannot_bypass_preflight(offline_codex: OfflineCodex):
    with pytest.raises(SupervisorPolicyError, match="preflight"):
        _send(offline_codex.transport)
    assert offline_codex.calls == []
    assert not offline_codex.transport.run_root.exists()


def test_failed_chatgpt_preflight_does_not_authorize_send(offline_codex: OfflineCodex):
    offline_codex.auth_status = "Logged in using an API key"
    with pytest.raises(SupervisorPolicyError, match="ChatGPT"):
        offline_codex.transport.validate_available()
    calls = len(offline_codex.calls)
    with pytest.raises(SupervisorPolicyError, match="preflight"):
        _send(offline_codex.transport)
    assert len(offline_codex.calls) == calls


def test_failed_revalidation_revokes_prior_preflight(offline_codex: OfflineCodex):
    offline_codex.transport.validate_available()
    offline_codex.auth_status = "Not logged in"
    with pytest.raises(SupervisorPolicyError, match="ChatGPT"):
        offline_codex.transport.validate_available()
    calls = len(offline_codex.calls)
    with pytest.raises(SupervisorPolicyError, match="preflight"):
        _send(offline_codex.transport)
    assert len(offline_codex.calls) == calls


def test_unknown_version_is_rejected_before_login(offline_codex: OfflineCodex):
    offline_codex.version = "codex-cli unqualified-version"
    with pytest.raises(SupervisorProtocolError, match="version has not been qualified"):
        offline_codex.transport.validate_available()
    assert len(offline_codex.calls) == 1


def test_hash_mismatch_is_rejected_before_login(offline_codex: OfflineCodex):
    offline_codex.executable.write_bytes(b"different executable")
    with pytest.raises(SupervisorProtocolError, match="hash has not been qualified"):
        offline_codex.transport.validate_available()
    assert len(offline_codex.calls) == 1


def test_changed_executable_is_rejected_before_send(offline_codex: OfflineCodex):
    offline_codex.transport.validate_available()
    calls = len(offline_codex.calls)
    offline_codex.executable.write_bytes(b"replacement after preflight")
    with pytest.raises(SupervisorProtocolError, match="hash has not been qualified"):
        _send(offline_codex.transport)
    assert len(offline_codex.calls) == calls


def test_unqualified_model_is_rejected_before_send(offline_codex: OfflineCodex):
    offline_codex.transport.validate_available()
    calls = len(offline_codex.calls)
    with pytest.raises(SupervisorPolicyError, match="qualified only for gpt-6-astra"):
        _send(offline_codex.transport, model="another-model")
    assert len(offline_codex.calls) == calls


def test_changed_catalog_is_rejected_before_send(
    offline_codex: OfflineCodex, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
):
    offline_codex.transport.validate_available()
    calls = len(offline_codex.calls)
    altered = tmp_path / "replacement-catalog.json"
    altered.write_bytes(subscription.CATALOG_PATH.read_bytes() + b" ")
    monkeypatch.setattr(subscription, "CATALOG_PATH", altered)
    with pytest.raises(SupervisorProtocolError, match="catalog integrity"):
        _send(offline_codex.transport)
    assert len(offline_codex.calls) == calls


def test_send_uses_pinned_standalone_subscription_profile(
    offline_codex: OfflineCodex, monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-reach-child")
    monkeypatch.setenv("CODEX_APP_TOOLS_PIPE_PATH", "must-not-reach-child")
    offline_codex.transport.validate_available()
    result = _send(offline_codex.transport)
    command, kwargs = offline_codex.calls[-1]
    assert command[:3] == [str(offline_codex.executable), "--no-daemon", "exec"]
    assert command[-2:] == ["--json", "-"]
    assert command[command.index("--model") + 1] == "gpt-6-astra"
    assert command[command.index("--sandbox") + 1] == "read-only"
    assert {"--ephemeral", "--ignore-user-config", "--ignore-rules"}.issubset(command)
    disabled = {command[index + 1] for index, item in enumerate(command) if item == "--disable"}
    assert {
        "shell_tool", "unified_exec", "code_mode", "code_mode_only", "code_mode_host",
        "multi_agent", "multi_agent_v2", "browser_use", "apps", "plugins", "hooks",
        "default_mode_request_user_input", "request_permissions_tool",
    }.issubset(disabled)
    profile = offline_codex.sent_profile
    config = profile["config"]
    assert config["forced_login_method"] == "chatgpt"
    assert config["model_provider"] == "openai"
    assert config["approval_policy"] == "never"
    assert config["web_search"] == "disabled"
    assert config["model_reasoning_effort"] == "low"
    assert config["history"]["persistence"] == "none"
    assert profile["schema"] == {"type": "object"}
    assert sha256(profile["catalog"]).hexdigest() == subscription.CATALOG_SHA256
    assert profile["instructions"] == subscription._INSTRUCTIONS
    assert all(path.parent == profile["work"] for path in profile["paths"])
    assert kwargs["input_text"] == "bounded packet"
    assert kwargs["timeout_seconds"] == 12
    assert "OPENAI_API_KEY" not in kwargs["env"]
    assert "CODEX_APP_TOOLS_PIPE_PATH" not in kwargs["env"]
    assert result.thread_id == "offline-thread"
    assert result.usage.input_tokens == 90
    assert json.loads(result.output_text) == {"answer": "bounded advice"}
    assert not profile["work"].exists()
