"""Content-free evidence for unresolved subscription transport failures."""

from __future__ import annotations

from enum import Enum
from hashlib import sha256

from localforge.errors import SupervisorProtocolError


class FailureStage(str, Enum):
    LAUNCH = "process_launch"
    TERMINATION = "process_termination"
    TIMEOUT = "process_timeout"
    CAPTURE_LIMIT = "capture_limit"
    CAPTURE_READ = "capture_read"
    INPUT_WRITE = "input_write"
    EXIT = "process_exit"
    DECISION_MISSING = "decision_missing"
    DECISION_OVERSIZED = "decision_oversized"
    EVENTS_INVALID = "events_invalid"
    DECISION_INVALID = "decision_invalid"
    UNEXPECTED = "unexpected_exception"


def _hint(stderr: bytes) -> str:
    # These are only observations from untrusted output, never billing proof.
    lowered = stderr.lower()
    for needle, hint in (
        (b"unexpected argument", "cli_argument_rejected"),
        (b"error loading configuration", "configuration_rejected"),
        (b"error parsing configuration", "configuration_rejected"),
        (b"refresh token", "authentication_error"),
        (b"unauthorized", "authentication_error"),
        (b"usage limit", "usage_limit"),
        (b"rate limit", "rate_limit"),
        (b"invalid schema", "schema_rejected"),
        (b"stream disconnected", "stream_disconnected"),
        (b"error sending request", "request_send_error"),
    ):
        if needle in lowered:
            return hint
    return "unclassified"


class CodexTransportFailure(SupervisorProtocolError):
    """Typed local failure with evidence that contains no captured content."""

    def __init__(
        self,
        message: str,
        stage: FailureStage,
        *,
        stdout: bytes = b"",
        stderr: bytes = b"",
        returncode: int | None = None,
        os_error: int | None = None,
    ) -> None:
        super().__init__(message)
        self._diagnostics = {
            "stage": stage.value,
            "hint": _hint(stderr),
            "returncode": returncode,
            "os_error": os_error,
            "stdout_bytes": len(stdout),
            "stderr_bytes": len(stderr),
            "stdout_sha256": sha256(stdout).hexdigest(),
            "stderr_sha256": sha256(stderr).hexdigest(),
        }

    @property
    def diagnostics(self) -> dict[str, str | int | None]:
        return dict(self._diagnostics)


def failure_diagnostics(error: Exception) -> dict[str, str | int | None]:
    if isinstance(error, CodexTransportFailure):
        return error.diagnostics
    # Never store arbitrary exception messages or exception class names.
    if isinstance(error, SupervisorProtocolError):
        stage = FailureStage.DECISION_INVALID
    elif isinstance(error, TimeoutError):
        stage = FailureStage.TIMEOUT
    else:
        stage = FailureStage.UNEXPECTED
    return {"stage": stage.value, "hint": "unclassified"}
