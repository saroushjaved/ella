"""Bounded subprocess capture for the trusted local Codex executable."""

from __future__ import annotations

import os
import signal
import subprocess
import threading
import time
from pathlib import Path
from typing import BinaryIO

from localforge.supervisor._codex_diagnostics import CodexTransportFailure, FailureStage

_CHUNK_BYTES = 8192


def _terminate_tree(process: subprocess.Popen[bytes]) -> None:
    """Stop this invocation and descendants, without using a command shell."""

    if os.name == "nt":
        system_root = os.environ.get("SystemRoot", r"C:\Windows")
        taskkill = Path(system_root) / "System32" / "taskkill.exe"
        try:
            subprocess.run(
                [str(taskkill), "/PID", str(process.pid), "/T", "/F"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
                check=False,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if process.poll() is None:
        process.kill()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired as exc:
        raise CodexTransportFailure(
            "Codex process termination is unresolved", FailureStage.TERMINATION,
        ) from exc


def run(
    command: list[str],
    *,
    input_text: str | None = None,
    cwd: Path,
    env: dict[str, str],
    timeout_seconds: int,
    output_limit: int = 1_048_576,
) -> subprocess.CompletedProcess[str]:
    """Capture at most ``output_limit`` combined stdout/stderr bytes.

    A nonzero exit is returned to the caller. Launch failures, unreadable pipes,
    timeout, and capture overflow fail with a typed error. Child output never
    appears in exception messages. All invocations use explicit argument lists.
    """

    if not command or timeout_seconds <= 0 or output_limit <= 0:
        raise ValueError("command, timeout, and output limit must be positive")
    deadline = time.monotonic() + timeout_seconds
    creation_flags = 0
    if os.name == "nt":
        creation_flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    try:
        process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE if input_text is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=cwd,
            env=env,
            creationflags=creation_flags,
            start_new_session=os.name != "nt",
        )
    except OSError as exc:
        raise CodexTransportFailure(
            "Codex process could not be started", FailureStage.LAUNCH,
            os_error=getattr(exc, "winerror", None) or exc.errno,
        ) from exc

    captured = [bytearray(), bytearray()]
    captured_bytes = 0
    failure: str | None = None
    failure_stage = FailureStage.UNEXPECTED
    lock = threading.Lock()
    failed = threading.Event()

    def record_failure(reason: str, stage: FailureStage) -> None:
        nonlocal failure, failure_stage
        with lock:
            if failure is None:
                failure = reason
                failure_stage = stage
        failed.set()

    def drain(stream: BinaryIO, index: int) -> None:
        nonlocal captured_bytes, failure, failure_stage
        try:
            while chunk := stream.read1(_CHUNK_BYTES):
                with lock:
                    remaining = output_limit - captured_bytes
                    keep = min(remaining, len(chunk))
                    if keep:
                        captured[index].extend(chunk[:keep])
                        captured_bytes += keep
                    if len(chunk) > remaining and failure is None:
                        failure = "Codex process output exceeded its byte limit"
                        failure_stage = FailureStage.CAPTURE_LIMIT
                        failed.set()
        except (OSError, ValueError):
            record_failure("Codex process output could not be read", FailureStage.CAPTURE_READ)
        finally:
            stream.close()

    def write_input(stream: BinaryIO) -> None:
        try:
            assert input_text is not None
            stream.write(input_text.encode("utf-8"))
            stream.flush()
        except BrokenPipeError:
            # The child may reject its arguments before reading stdin. Preserve
            # its exit status so the transport can classify the failure.
            pass
        except (OSError, ValueError):
            record_failure("Codex process input could not be written", FailureStage.INPUT_WRITE)
        finally:
            try:
                stream.close()
            except OSError:
                pass

    assert process.stdout is not None and process.stderr is not None
    threads = [
        threading.Thread(target=drain, args=(process.stdout, 0), daemon=True),
        threading.Thread(target=drain, args=(process.stderr, 1), daemon=True),
    ]
    if process.stdin is not None:
        threads.append(threading.Thread(target=write_input, args=(process.stdin,), daemon=True))
    for thread in threads:
        thread.start()
    try:
        while process.poll() is None or any(thread.is_alive() for thread in threads):
            if failed.is_set():
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                record_failure("Codex process exceeded its timeout", FailureStage.TIMEOUT)
                break
            failed.wait(min(remaining, 0.02))
        if failed.is_set():
            _terminate_tree(process)
            for thread in threads:
                thread.join(timeout=1)
            with lock:
                evidence = (bytes(captured[0]), bytes(captured[1]))
            raise CodexTransportFailure(
                failure or "Codex process outcome is unresolved", failure_stage,
                stdout=evidence[0], stderr=evidence[1], returncode=process.returncode,
            )
        return subprocess.CompletedProcess(
            args=command,
            returncode=process.returncode,
            stdout=captured[0].decode("utf-8", errors="replace"),
            stderr=captured[1].decode("utf-8", errors="replace"),
        )
    except BaseException:
        if process.poll() is None:
            _terminate_tree(process)
        raise
