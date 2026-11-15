"""Cross-language wire hashing against the actual fixed .NET runner."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from localforge.serialization import canonical_json_bytes
from localforge.sandbox import build_sandbox_request
from tests.m6.test_protocol import (
    ATTEMPT,
    OPERATION,
    RUN,
    SESSION,
    _entry,
    _request,
    _result,
)
from localforge.profiles import build_python_profile


RUNNER = Path(__file__).resolve().parents[2] / "build" / "guest-runner" / "LocalForge.GuestRunner.exe"


def _runner_hash(path: Path, excluded: str | None = None) -> str:
    command = [str(RUNNER), "--canonical-sha256", str(path)]
    if excluded is not None:
        command.append(excluded)
    completed = subprocess.run(command, check=True, capture_output=True, text=True, timeout=30)
    return completed.stdout.strip()


@pytest.mark.skipif(not RUNNER.is_file(), reason="fixed .NET guest runner has not been built")
def test_published_runner_agrees_with_python_request_hash(tmp_path: Path) -> None:
    request = _request()
    path = tmp_path / "request.json"
    path.write_bytes(canonical_json_bytes(request))
    assert _runner_hash(path, "request_hash") == request.request_hash


@pytest.mark.skipif(not RUNNER.is_file(), reason="fixed .NET guest runner has not been built")
def test_published_runner_agrees_with_python_result_hash(tmp_path: Path) -> None:
    result = _result(_request())
    path = tmp_path / "result.json"
    path.write_bytes(canonical_json_bytes(result))
    assert _runner_hash(path, "result_hash") == result.result_hash


@pytest.mark.skipif(not RUNNER.is_file(), reason="fixed .NET guest runner has not been built")
def test_published_runner_preserves_non_ascii_canonical_strings(tmp_path: Path) -> None:
    base = _request()
    request = build_sandbox_request(
        run_id=RUN,
        operation_id=OPERATION,
        session_id=SESSION,
        attempt_id=ATTEMPT,
        nonce="a" * 64,
        source_revision="1" * 40,
        tree_sha="2" * 40,
        source_manifest_hash="b" * 64,
        policy=build_python_profile(),
        environment_entries=base.environment_entries,
        runner_sha256="c" * 64,
        created_at=base.created_at,
        expires_at=base.expires_at,
        source_entries=(_entry("src/café.py", b"print(1)\n"),),
        command_ids=("pytest",),
    )
    path = tmp_path / "unicode-request.json"
    path.write_bytes(canonical_json_bytes(request))
    assert _runner_hash(path, "request_hash") == request.request_hash


@pytest.mark.skipif(not RUNNER.is_file(), reason="fixed .NET guest runner has not been built")
def test_published_runner_rejects_duplicate_json_keys(tmp_path: Path) -> None:
    path = tmp_path / "duplicate.json"
    path.write_text('{"a":1,"a":2}', encoding="utf-8")
    completed = subprocess.run(
        [str(RUNNER), "--canonical-sha256", str(path)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert completed.returncode != 0
    assert "duplicate input JSON property" in completed.stderr
