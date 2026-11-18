"""Bounded JSON control messages on a current-user-only Windows named pipe.

The pipe owns one instance for its entire lifetime, uses an explicit protected
DACL for the process-token user, and rejects remote clients. Only the supplied
handler decides what a command does; this module never dispatches paths or code.
"""

from __future__ import annotations

import ctypes
import json
import math
import os
import re
import struct
import threading
import time
from collections.abc import Callable
from ctypes import wintypes
from typing import Any, Literal

from pydantic import UUID4, Field, JsonValue, ValidationError, field_validator

from localforge.conductor.owner_lock import CurrentUserPipeEndpoint
from localforge.domain._base import SchemaModel

MAX_FRAME_BYTES = 256 * 1024
MAX_DOCUMENT_BYTES = 192 * 1024
MAX_JSON_NODES = 4096
MAX_JSON_DEPTH = 16
_HEADER = struct.Struct("!I")
_ACK = b"\x06"
_ENDPOINT = re.compile(r"^\\\\\.\\pipe\\localforge-[a-zA-Z0-9-]{1,100}$")
_MAX_VERSION = (1 << 63) - 1


class IPCError(Exception):
    """A control connection failed without executing an unvalidated message."""


class IPCUnavailableError(IPCError):
    """The owner endpoint is unavailable or its OS security cannot be established."""


class IPCProtocolError(IPCError):
    """A peer sent an invalid or oversized frame."""


class IPCTimeoutError(IPCError, TimeoutError):
    """The connection or I/O deadline expired; the operation may still be running."""


class IPCConnectionTimeoutError(IPCTimeoutError):
    """No peer was connected, so the operation was definitely not transmitted."""


def _bounded_document(value: Any) -> Any:
    if type(value) is not dict:
        raise ValueError("control data must be a JSON object")
    pending = [(value, 0)]
    nodes = 0
    while pending:
        item, depth = pending.pop()
        nodes += 1
        if nodes > MAX_JSON_NODES or depth > MAX_JSON_DEPTH:
            raise ValueError("control data exceeds its structure bounds")
        if type(item) is dict:
            for key, child in item.items():
                if type(key) is not str or not key or len(key) > 128:
                    raise ValueError("control data keys must be bounded strings")
                pending.append((child, depth + 1))
        elif type(item) is list:
            pending.extend((child, depth + 1) for child in item)
        elif type(item) is str:
            if len(item) > 64 * 1024:
                raise ValueError("control data strings exceed their bound")
        elif type(item) is float:
            if not math.isfinite(item):
                raise ValueError("control data numbers must be finite")
        elif item is not None and type(item) not in {int, bool}:
            raise ValueError("control data must contain only JSON values")
    try:
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (ValueError, UnicodeError) as exc:
        raise ValueError("control data must be valid JSON") from exc
    if len(encoded) > MAX_DOCUMENT_BYTES:
        raise ValueError("control data exceeds its byte bound")
    return value


class _ControlModel(SchemaModel):
    @field_validator("schema_version", mode="before")
    @classmethod
    def exact_version(cls, value: Any) -> Any:
        if type(value) is not int or value != 1:
            raise ValueError("control protocol version must be integer 1")
        return value


class ControlRequest(_ControlModel):
    operation_id: UUID4
    command: Literal[
        "init", "plan", "run", "build", "status", "inspect", "failures",
        "pause", "resume", "cancel", "report", "projects",
    ]
    project_id: UUID4 | None = None
    expected_version: int | None = Field(default=None, ge=0, le=_MAX_VERSION)
    arguments: dict[str, JsonValue] = Field(default_factory=dict)

    @field_validator("arguments", mode="before")
    @classmethod
    def bounded_arguments(cls, value: Any) -> Any:
        return _bounded_document(value)


class ControlResponse(_ControlModel):
    operation_id: UUID4
    project_id: UUID4 | None = None
    project_version: int | None = Field(default=None, ge=0, le=_MAX_VERSION)
    status: Literal["completed", "accepted", "failed"]
    result: dict[str, JsonValue] = Field(default_factory=dict)
    error_type: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_]{0,63}$")

    @field_validator("result", mode="before")
    @classmethod
    def bounded_result(cls, value: Any) -> Any:
        return _bounded_document(value)


def _encode_frame(message: ControlRequest | ControlResponse) -> bytes:
    # Revalidate nested dictionaries, which can be mutated even on a frozen model.
    try:
        validated = type(message).model_validate_json(message.model_dump_json())
        payload = validated.model_dump_json().encode("utf-8")
    except (ValidationError, ValueError, UnicodeError) as exc:
        raise IPCProtocolError("invalid control message") from exc
    if not payload or len(payload) + _HEADER.size > MAX_FRAME_BYTES:
        raise IPCProtocolError("control frame exceeds its byte bound")
    return _HEADER.pack(len(payload)) + payload


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, child in pairs:
        if key in value:
            raise ValueError("duplicate JSON member")
        value[key] = child
    return value


def _invalid_constant(value: str) -> None:
    raise ValueError("nonfinite JSON number")


def _decode_payload[Message: (ControlRequest, ControlResponse)](
    payload: bytes, model: type[Message],
) -> Message:
    if not payload or len(payload) + _HEADER.size > MAX_FRAME_BYTES:
        raise IPCProtocolError("control frame exceeds its byte bound")
    try:
        # Python's JSON decoder checks duplicate keys; Pydantic then checks the
        # strict versioned contract while accepting UUID text in JSON mode.
        document = json.loads(payload, object_pairs_hook=_unique_object, parse_constant=_invalid_constant)
        if type(document) is not dict or "schema_version" not in document:
            raise ValueError("control protocol version is required")
        return model.model_validate_json(payload)
    except (ValidationError, ValueError, UnicodeError, RecursionError) as exc:
        raise IPCProtocolError("invalid versioned control JSON") from exc


def _validate_endpoint(endpoint: CurrentUserPipeEndpoint) -> None:
    if not isinstance(endpoint, CurrentUserPipeEndpoint):
        raise IPCUnavailableError("a current-user pipe endpoint is required")
    if (
        endpoint.security_scope != "current_user"
        or not endpoint.requires_explicit_acl
        or _ENDPOINT.fullmatch(endpoint.name) is None
    ):
        raise IPCUnavailableError("only local explicitly secured LocalForge pipes are supported")


def _deadline(timeout_seconds: float) -> float:
    if (
        isinstance(timeout_seconds, bool)
        or not isinstance(timeout_seconds, (int, float))
        or not math.isfinite(timeout_seconds)
        or timeout_seconds <= 0
        or timeout_seconds > 300
    ):
        raise ValueError("IPC timeout must be finite and between 0 and 300 seconds")
    return time.monotonic() + timeout_seconds


class _SecurityAttributes(ctypes.Structure):
    _fields_ = [
        ("nLength", wintypes.DWORD),
        ("lpSecurityDescriptor", ctypes.c_void_p),
        ("bInheritHandle", wintypes.BOOL),
    ]


class _Overlapped(ctypes.Structure):
    _fields_ = [
        ("Internal", ctypes.c_size_t), ("InternalHigh", ctypes.c_size_t),
        ("Offset", wintypes.DWORD), ("OffsetHigh", wintypes.DWORD),
        ("hEvent", wintypes.HANDLE),
    ]


class _SidAndAttributes(ctypes.Structure):
    _fields_ = [("Sid", ctypes.c_void_p), ("Attributes", wintypes.DWORD)]


class _Win32:
    """Small typed Win32 surface; importing this module is safe on other OSes."""

    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
    ERROR_IO_PENDING = 997
    ERROR_OPERATION_ABORTED = 995
    ERROR_PIPE_CONNECTED = 535
    WAIT_OBJECT_0 = 0
    WAIT_TIMEOUT = 258
    INFINITE = 0xFFFFFFFF

    def __init__(self) -> None:
        if os.name != "nt":
            raise IPCUnavailableError("LocalForge control IPC requires Windows named pipes")
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.advapi = ctypes.WinDLL("advapi32", use_last_error=True)
        self._bind(self.kernel, "GetCurrentProcess", [], wintypes.HANDLE)
        self._bind(self.kernel, "OpenProcess", [wintypes.DWORD, wintypes.BOOL,
                   wintypes.DWORD], wintypes.HANDLE)
        for name in ("GetNamedPipeServerProcessId", "GetNamedPipeClientProcessId"):
            self._bind(self.kernel, name, [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)],
                       wintypes.BOOL)
        self._bind(self.kernel, "CloseHandle", [wintypes.HANDLE], wintypes.BOOL)
        self._bind(self.kernel, "LocalFree", [ctypes.c_void_p], ctypes.c_void_p)
        self._bind(self.kernel, "CreateEventW", [ctypes.c_void_p, wintypes.BOOL,
                   wintypes.BOOL, wintypes.LPCWSTR], wintypes.HANDLE)
        self._bind(self.kernel, "WaitForSingleObject", [wintypes.HANDLE, wintypes.DWORD],
                   wintypes.DWORD)
        self._bind(self.kernel, "CreateNamedPipeW", [wintypes.LPCWSTR, wintypes.DWORD,
                   wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                   wintypes.DWORD, ctypes.POINTER(_SecurityAttributes)], wintypes.HANDLE)
        self._bind(self.kernel, "ConnectNamedPipe", [wintypes.HANDLE,
                   ctypes.POINTER(_Overlapped)], wintypes.BOOL)
        self._bind(self.kernel, "DisconnectNamedPipe", [wintypes.HANDLE], wintypes.BOOL)
        self._bind(self.kernel, "CreateFileW", [wintypes.LPCWSTR, wintypes.DWORD,
                   wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
                   wintypes.HANDLE], wintypes.HANDLE)
        for name in ("ReadFile", "WriteFile"):
            self._bind(self.kernel, name, [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                       ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(_Overlapped)],
                       wintypes.BOOL)
        self._bind(self.kernel, "GetOverlappedResult", [wintypes.HANDLE,
                   ctypes.POINTER(_Overlapped), ctypes.POINTER(wintypes.DWORD), wintypes.BOOL],
                   wintypes.BOOL)
        self._bind(self.kernel, "CancelIoEx", [wintypes.HANDLE, ctypes.POINTER(_Overlapped)],
                   wintypes.BOOL)
        self._bind(self.advapi, "OpenProcessToken", [wintypes.HANDLE, wintypes.DWORD,
                   ctypes.POINTER(wintypes.HANDLE)], wintypes.BOOL)
        self._bind(self.advapi, "GetTokenInformation", [wintypes.HANDLE, wintypes.DWORD,
                   ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)],
                   wintypes.BOOL)
        self._bind(self.advapi, "ConvertSidToStringSidW", [ctypes.c_void_p,
                   ctypes.POINTER(ctypes.c_void_p)], wintypes.BOOL)
        self._bind(self.advapi, "ConvertStringSecurityDescriptorToSecurityDescriptorW",
                   [wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p),
                    ctypes.POINTER(wintypes.DWORD)], wintypes.BOOL)

    @staticmethod
    def _bind(library: Any, name: str, arguments: list[Any], result: Any) -> None:
        function = getattr(library, name)
        function.argtypes = arguments
        function.restype = result

    @staticmethod
    def error(action: str) -> IPCUnavailableError:
        # Stable diagnostics contain the OS error number, never a packet or path.
        return IPCUnavailableError(f"named pipe {action} failed (Windows error {ctypes.get_last_error()})")

    def user_sid(self) -> str:
        return self.process_user_sid(self.kernel.GetCurrentProcess())

    def process_user_sid(self, process: int) -> str:
        token = wintypes.HANDLE()
        if not self.advapi.OpenProcessToken(process, 0x0008, ctypes.byref(token)):
            raise self.error("token query")
        try:
            size = wintypes.DWORD()
            self.advapi.GetTokenInformation(token, 1, None, 0, ctypes.byref(size))
            if not size.value or size.value > 64 * 1024:
                raise self.error("token size query")
            information = ctypes.create_string_buffer(size.value)
            if not self.advapi.GetTokenInformation(token, 1, information, size,
                                                   ctypes.byref(size)):
                raise self.error("token user query")
            sid = ctypes.cast(information, ctypes.POINTER(_SidAndAttributes)).contents.Sid
            text = ctypes.c_void_p()
            if not self.advapi.ConvertSidToStringSidW(sid, ctypes.byref(text)):
                raise self.error("SID conversion")
            try:
                return ctypes.wstring_at(text)
            finally:
                self.kernel.LocalFree(text)
        finally:
            self.kernel.CloseHandle(token)

    def verify_peer_user(self, handle: int, peer: Literal["server", "client"]) -> None:
        # A matching endpoint name alone does not authenticate its creator. An
        # unrelated user could precreate that name with an ACL granting us access.
        # Query the connected kernel peer, then compare its actual process token.
        process_id = wintypes.DWORD()
        function = (self.kernel.GetNamedPipeServerProcessId if peer == "server"
                    else self.kernel.GetNamedPipeClientProcessId)
        if not function(handle, ctypes.byref(process_id)) or not process_id.value:
            raise self.error("peer identity query")
        process = self.kernel.OpenProcess(0x1000, False, process_id.value)
        if not process:
            raise self.error("peer process query")
        try:
            if self.process_user_sid(process) != self.user_sid():
                raise IPCUnavailableError("named pipe peer is not the current token user")
        finally:
            self.kernel.CloseHandle(process)

    def create_pipe(self, endpoint: CurrentUserPipeEndpoint) -> int:
        descriptor = ctypes.c_void_p()
        # Protected DACL: exactly one allow ACE, for the actual process token user.
        sddl = f"D:P(A;;GA;;;{self.user_sid()})"
        if not self.advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW(
            sddl, 1, ctypes.byref(descriptor), None,
        ):
            raise self.error("ACL construction")
        try:
            attributes = _SecurityAttributes(ctypes.sizeof(_SecurityAttributes), descriptor, False)
            handle = self.kernel.CreateNamedPipeW(
                endpoint.name,
                0x00000003 | 0x40000000 | 0x00080000,  # duplex, overlapped, FIRST_PIPE_INSTANCE
                0x00000008,  # byte stream, blocking wait, REJECT_REMOTE_CLIENTS
                1, MAX_FRAME_BYTES + 4, MAX_FRAME_BYTES + 4, 1000,
                ctypes.byref(attributes),
            )
            if handle == self.INVALID_HANDLE_VALUE:
                raise self.error("first-instance creation")
            return handle
        finally:
            self.kernel.LocalFree(descriptor)

    def _finish(
        self, handle: int, operation: _Overlapped, deadline: float,
        stopped: threading.Event | None,
    ) -> int:
        while True:
            if stopped is not None and stopped.is_set():
                raise IPCUnavailableError("named pipe server is closing")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise IPCTimeoutError("named pipe I/O deadline expired")
            wait = self.kernel.WaitForSingleObject(
                operation.hEvent, max(1, min(50, math.ceil(remaining * 1000))),
            )
            if wait == self.WAIT_TIMEOUT:
                continue
            if wait != self.WAIT_OBJECT_0:
                raise self.error("completion wait")
            transferred = wintypes.DWORD()
            if not self.kernel.GetOverlappedResult(handle, ctypes.byref(operation),
                                                   ctypes.byref(transferred), False):
                raise self.error("I/O completion")
            return transferred.value

    def perform(
        self, handle: int, kind: str, *, data: bytes | None = None, size: int = 0,
        deadline: float, stopped: threading.Event | None = None,
    ) -> bytes | int:
        event = self.kernel.CreateEventW(None, True, False, None)
        if not event:
            raise self.error("event creation")
        operation = _Overlapped(hEvent=event)
        buffer = ctypes.create_string_buffer(data) if data is not None else ctypes.create_string_buffer(size)
        transferred = wintypes.DWORD()
        pending = False
        try:
            if time.monotonic() >= deadline:
                raise IPCTimeoutError("named pipe I/O deadline expired")
            if kind == "connect":
                succeeded = self.kernel.ConnectNamedPipe(handle, ctypes.byref(operation))
            else:
                function = self.kernel.ReadFile if kind == "read" else self.kernel.WriteFile
                succeeded = function(handle, buffer, len(data) if data is not None else size,
                                     ctypes.byref(transferred), ctypes.byref(operation))
            if not succeeded:
                error = ctypes.get_last_error()
                if kind == "connect" and error == self.ERROR_PIPE_CONNECTED:
                    return 0
                if error != self.ERROR_IO_PENDING:
                    raise self.error(kind)
                pending = True
                transferred.value = self._finish(handle, operation, deadline, stopped)
                pending = False
            return buffer.raw[:transferred.value] if kind == "read" else transferred.value
        finally:
            if pending:
                # Windows must finish cancellation before OVERLAPPED and its data
                # buffers are released. Named-pipe operations are kernel-local.
                self.kernel.CancelIoEx(handle, ctypes.byref(operation))
                self.kernel.WaitForSingleObject(event, self.INFINITE)
            self.kernel.CloseHandle(event)

    def read_exact(
        self, handle: int, size: int, deadline: float, stopped: threading.Event | None = None,
    ) -> bytes:
        parts: list[bytes] = []
        remaining = size
        while remaining:
            chunk = self.perform(handle, "read", size=remaining, deadline=deadline, stopped=stopped)
            if not chunk:
                raise IPCUnavailableError("named pipe peer disconnected")
            assert isinstance(chunk, bytes)
            parts.append(chunk)
            remaining -= len(chunk)
        return b"".join(parts)

    def read_frame[Message: (ControlRequest, ControlResponse)](
        self, handle: int, model: type[Message], deadline: float,
        stopped: threading.Event | None = None,
    ) -> Message:
        length = _HEADER.unpack(self.read_exact(handle, _HEADER.size, deadline, stopped))[0]
        if not 0 < length <= MAX_FRAME_BYTES - _HEADER.size:
            raise IPCProtocolError("control frame exceeds its byte bound")
        return _decode_payload(self.read_exact(handle, length, deadline, stopped), model)

    def write_all(
        self, handle: int, data: bytes, deadline: float, stopped: threading.Event | None = None,
    ) -> None:
        offset = 0
        while offset < len(data):
            written = self.perform(handle, "write", data=data[offset:], deadline=deadline, stopped=stopped)
            if not written:
                raise IPCUnavailableError("named pipe peer disconnected")
            assert isinstance(written, int)
            offset += written


class NamedPipeServer:
    """One bounded connection at a time; invoke the handler on a daemon IPC thread.

    The handler should post mutations to the conductor loop and return promptly.
    Timing out a client never implies that an accepted command was rolled back.
    """

    def __init__(
        self, endpoint: CurrentUserPipeEndpoint,
        handler: Callable[[ControlRequest], ControlResponse], *, io_timeout_seconds: float = 10,
    ) -> None:
        _validate_endpoint(endpoint)
        _deadline(io_timeout_seconds)
        self.endpoint = endpoint
        self.handler = handler
        self.io_timeout_seconds = io_timeout_seconds
        self._api: _Win32 | None = None
        self._handle: int | None = None
        self._thread: threading.Thread | None = None
        self._stopped = threading.Event()
        self._lifecycle = threading.Lock()

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive() and not self._stopped.is_set()

    def start(self) -> None:
        with self._lifecycle:
            if self._stopped.is_set():
                raise IPCError("a closed named pipe server cannot be started")
            if self._thread is not None:
                raise IPCError("named pipe server cannot be started twice")
            self._api = _Win32()
            self._handle = self._api.create_pipe(self.endpoint)
            self._thread = threading.Thread(target=self._serve, name="localforge-control-ipc", daemon=True)
            try:
                self._thread.start()
            except BaseException:
                self._api.kernel.CloseHandle(self._handle)
                self._handle = None
                self._thread = None
                raise

    def _serve(self) -> None:
        assert self._api is not None and self._handle is not None
        api, handle = self._api, self._handle
        try:
            while not self._stopped.is_set():
                try:
                    # Idle accept is periodically cancelled to check shutdown.
                    api.perform(handle, "connect", deadline=_deadline(self.io_timeout_seconds),
                                stopped=self._stopped)
                    api.verify_peer_user(handle, "client")
                    deadline = _deadline(self.io_timeout_seconds)
                    message = api.read_frame(handle, ControlRequest, deadline, self._stopped)
                    try:
                        response = self.handler(message)
                        if (
                            not isinstance(response, ControlResponse)
                            or response.operation_id != message.operation_id
                            or (message.project_id is not None and response.project_id != message.project_id)
                        ):
                            raise IPCProtocolError("handler returned an unrelated response")
                        frame = _encode_frame(response)
                    except Exception:  # noqa: BLE001 - contain arbitrary handler failures at IPC boundary
                        frame = _encode_frame(ControlResponse(
                            operation_id=message.operation_id, project_id=message.project_id,
                            status="failed", error_type="handler_error",
                        ))
                    # Give the response its own bounded I/O budget after dispatch.
                    deadline = _deadline(self.io_timeout_seconds)
                    api.write_all(handle, frame, deadline, self._stopped)
                    # Disconnect discards unread bytes, so use a bounded ACK instead
                    # of the unbounded FlushFileBuffers wait.
                    if api.read_exact(handle, 1, deadline, self._stopped) != _ACK:
                        raise IPCProtocolError("invalid control acknowledgement")
                except IPCError:
                    pass  # A malformed or stalled client never stops the owner.
                finally:
                    api.kernel.DisconnectNamedPipe(handle)
        finally:
            with self._lifecycle:
                api.kernel.CloseHandle(handle)
                self._handle = None

    def close(self) -> None:
        with self._lifecycle:
            self._stopped.set()
            api, handle, thread = self._api, self._handle, self._thread
            if api is not None and handle is not None:
                api.kernel.CancelIoEx(handle, None)
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2)
            if thread.is_alive():
                raise IPCUnavailableError("named pipe handler has not stopped")


def request(
    endpoint: CurrentUserPipeEndpoint, message: ControlRequest, timeout_seconds: float = 10,
) -> ControlResponse:
    """Submit one JSON request with a deadline covering connect, write, read and ACK."""
    _validate_endpoint(endpoint)
    if not isinstance(message, ControlRequest):
        raise IPCProtocolError("a validated control request is required")
    deadline = _deadline(timeout_seconds)
    frame = _encode_frame(message)
    api = _Win32()
    handle = api.INVALID_HANDLE_VALUE
    try:
        while handle == api.INVALID_HANDLE_VALUE:
            if time.monotonic() >= deadline:
                raise IPCConnectionTimeoutError("named pipe connection deadline expired")
            handle = api.kernel.CreateFileW(
                endpoint.name, 0x80000000 | 0x40000000, 0, None, 3,
                0x40000000 | 0x00100000 | 0x00010000, None,
                # OVERLAPPED, SECURITY_SQOS_PRESENT, SECURITY_IDENTIFICATION:
                # the server may identify this client but cannot impersonate it.
            )
            if handle == api.INVALID_HANDLE_VALUE:
                if ctypes.get_last_error() not in {2, 231}:  # absent or busy
                    raise api.error("client open")
                time.sleep(min(0.01, max(0, deadline - time.monotonic())))
        api.verify_peer_user(handle, "server")
        api.write_all(handle, frame, deadline)
        response = api.read_frame(handle, ControlResponse, deadline)
        if response.operation_id != message.operation_id:
            raise IPCProtocolError("response operation does not match the request")
        if message.project_id is not None and response.project_id != message.project_id:
            raise IPCProtocolError("response project does not match the request")
        api.write_all(handle, _ACK, deadline)
        return response
    finally:
        if handle != api.INVALID_HANDLE_VALUE:
            api.kernel.CloseHandle(handle)
