from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from localforge.errors import SupervisorProtocolError
from localforge.supervisor._codex_diagnostics import CodexTransportFailure
from localforge.supervisor._codex_process import run


def invoke(tmp_path: Path, source: str, **kwargs) -> subprocess.CompletedProcess[str]:
    return run(
        [sys.executable, "-I", "-c", source],
        cwd=tmp_path,
        env=dict(os.environ),
        timeout_seconds=kwargs.pop("timeout_seconds", 10),
        **kwargs,
    )


def test_captures_utf8_input_both_streams_and_nonzero_exit(tmp_path: Path) -> None:
    result = invoke(
        tmp_path,
        "import sys; data=sys.stdin.buffer.read(); sys.stdout.buffer.write(data); "
        "sys.stderr.buffer.write(b'error evidence'); sys.exit(7)",
        input_text="subscription \u03bb\n",
    )
    assert result.returncode == 7
    assert result.stdout == "subscription \u03bb\n"
    assert result.stderr == "error evidence"


def test_combined_capture_limit_applies_across_streams(tmp_path: Path) -> None:
    with pytest.raises(SupervisorProtocolError, match="byte limit") as caught:
        invoke(
            tmp_path,
            "import sys; sys.stdout.buffer.write(b'o'*600); "
            "sys.stderr.buffer.write(b's'*600)",
            output_limit=1000,
        )
    assert "ssss" not in str(caught.value)
    assert isinstance(caught.value, CodexTransportFailure)
    evidence = caught.value.diagnostics
    assert evidence["stage"] == "capture_limit"
    assert evidence["stdout_bytes"] + evidence["stderr_bytes"] == 1000


def test_exact_limit_succeeds_and_decoding_replaces_invalid_utf8(tmp_path: Path) -> None:
    result = invoke(tmp_path, "import sys; sys.stdout.buffer.write(b'\\xff'*100)", output_limit=100)
    assert result.returncode == 0
    assert result.stdout == "\ufffd" * 100


def test_timeout_is_bounded_when_child_never_reads_stdin(tmp_path: Path) -> None:
    started = time.monotonic()
    with pytest.raises(CodexTransportFailure, match="timeout") as caught:
        invoke(
            tmp_path,
            "import time; time.sleep(30)",
            input_text="x" * 1_000_000,
            timeout_seconds=1,
        )
    assert time.monotonic() - started < 15
    assert caught.value.diagnostics["stage"] == "process_timeout"


def test_timeout_terminates_owned_descendant(tmp_path: Path) -> None:
    marker = tmp_path / "descendant-survived.txt"
    child = "import time; from pathlib import Path; time.sleep(4); Path('descendant-survived.txt').write_text('bad')"
    source = (
        "import subprocess, sys, time; "
        f"subprocess.Popen([sys.executable, '-I', '-c', {child!r}]); "
        "time.sleep(30)"
    )
    with pytest.raises(SupervisorProtocolError, match="timeout"):
        invoke(tmp_path, source, timeout_seconds=1)
    time.sleep(4)
    assert not marker.exists()


def test_launch_error_is_typed_and_does_not_expose_environment(tmp_path: Path) -> None:
    with pytest.raises(CodexTransportFailure, match="could not be started") as caught:
        run(
            [str(tmp_path / "missing-codex.exe")],
            cwd=tmp_path,
            env={"SECRET_VALUE": "do-not-print"},
            timeout_seconds=1,
        )
    assert caught.value.diagnostics["stage"] == "process_launch"
    assert isinstance(caught.value.diagnostics["os_error"], int)
    assert "SECRET_VALUE" not in str(caught.value.diagnostics)
