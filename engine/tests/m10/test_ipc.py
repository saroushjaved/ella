"""Protocol rejection and native security/transport gates for the control pipe."""

from __future__ import annotations

import ctypes
import json
import os
import struct
import threading
import time
from ctypes import wintypes
from types import SimpleNamespace
from uuid import uuid1, uuid4

import pytest
from pydantic import ValidationError

from localforge.conductor.ipc import (
    MAX_FRAME_BYTES,
    MAX_JSON_DEPTH,
    ControlRequest,
    ControlResponse,
    IPCConnectionTimeoutError,
    IPCError,
    IPCProtocolError,
    IPCTimeoutError,
    IPCUnavailableError,
    NamedPipeServer,
    _decode_payload,
    _encode_frame,
    _Win32,
    request,
)
from localforge.conductor.owner_lock import CurrentUserPipeEndpoint


def _message(**changes) -> ControlRequest:
    values = {"operation_id": uuid4(), "command": "status"}
    values.update(changes)
    return ControlRequest(**values)


def _endpoint() -> CurrentUserPipeEndpoint:
    return CurrentUserPipeEndpoint(rf"\\.\pipe\localforge-m10-test-{uuid4().hex}")


def test_request_and_response_versioned_length_frames_roundtrip():
    message = _message(project_id=uuid4(), expected_version=9,
                       arguments={"nested": [None, True, 12, 0.5, {"text": "سلام"}]})
    frame = _encode_frame(message)
    assert struct.unpack("!I", frame[:4])[0] == len(frame) - 4
    assert _decode_payload(frame[4:], ControlRequest) == message
    response = ControlResponse(operation_id=message.operation_id, project_id=message.project_id,
                               project_version=10, status="accepted", result={"ok": True})
    assert _decode_payload(_encode_frame(response)[4:], ControlResponse) == response


@pytest.mark.parametrize("changes", [
    {"operation_id": uuid1()}, {"command": "execute"}, {"project_id": uuid1()},
    {"expected_version": -1}, {"expected_version": True}, {"expected_version": "3"},
    {"unknown": "ignored"}, {"arguments": {"function": lambda: 1}},
    {"arguments": {"blob": b"abc"}}, {"arguments": {"float": float("inf")}},
    {"arguments": {"float": float("nan")}}, {"arguments": {1: "value"}},
    {"arguments": {"": "value"}}, {"arguments": {"x" * 129: "value"}},
    {"arguments": {"text": "a" * (64 * 1024 + 1)}},
    {"arguments": {"too_many": [None] * 4096}},
    {"arguments": {"large": ["x" * 65536] * 3}},
])
def test_request_rejects_unapproved_commands_types_and_bounds(changes):
    with pytest.raises(ValidationError):
        _message(**changes)


def test_request_rejects_deep_json():
    child = None
    for _ in range(MAX_JSON_DEPTH + 1):
        child = [child]
    with pytest.raises(ValidationError):
        _message(arguments={"deep": child})


@pytest.mark.parametrize("payload", [
    b"", b"\xff", b"{", b"[]", b'{"schema_version":1,"schema_version":2}',
    b'{"schema_version":1,"x":NaN}', b"x" * (MAX_FRAME_BYTES + 1),
], ids=["empty", "invalid_utf8", "incomplete", "array", "duplicate", "nan", "oversized"])
def test_invalid_json_and_frame_bytes_fail_closed(payload):
    with pytest.raises(IPCProtocolError):
        _decode_payload(payload, ControlRequest)


@pytest.mark.parametrize("version", [0, 2, "1", True, None])
def test_protocol_version_mismatch_fails_closed(version):
    document = _message().model_dump(mode="json")
    document["schema_version"] = version
    with pytest.raises(IPCProtocolError):
        _decode_payload(json.dumps(document).encode(), ControlRequest)


def test_mutated_nested_argument_is_revalidated_before_transmission():
    message = _message()
    message.arguments["function"] = lambda: 1
    with pytest.raises(IPCProtocolError):
        _encode_frame(message)


@pytest.mark.parametrize("error_type", ["ValueError", "dangerous\ntext", "x" * 65, ""])
def test_response_error_types_are_safe_stable_codes(error_type):
    with pytest.raises(ValidationError):
        ControlResponse(operation_id=uuid4(), status="failed", error_type=error_type)


@pytest.mark.parametrize("endpoint", [
    CurrentUserPipeEndpoint(r"\\server\pipe\localforge-m10-test"),
    CurrentUserPipeEndpoint(r"\\.\pipe\unrelated-service"),
    CurrentUserPipeEndpoint(r"\\.\pipe\localforge-m10-test", security_scope="everyone"),
    CurrentUserPipeEndpoint(r"\\.\pipe\localforge-m10-test", requires_explicit_acl=False),
    CurrentUserPipeEndpoint(r"\\.\pipe\localforge-test\nested"),
])
def test_endpoint_rejects_remote_unsecured_or_foreign_pipe_names(endpoint):
    with pytest.raises(IPCUnavailableError):
        NamedPipeServer(endpoint, lambda _: None)


@pytest.mark.parametrize("timeout", [-1, 0, True, float("inf"), float("nan"), 301, "10"])
def test_connection_timeout_is_bounded(timeout):
    with pytest.raises(ValueError):
        request(_endpoint(), _message(), timeout)


def test_unsupported_os_fails_closed(monkeypatch):
    monkeypatch.setattr("localforge.conductor.ipc.os.name", "posix")
    with pytest.raises(IPCUnavailableError, match="requires Windows"):
        NamedPipeServer(_endpoint(), lambda _: None).start()
    with pytest.raises(IPCUnavailableError, match="requires Windows"):
        request(_endpoint(), _message())


def test_closed_server_cannot_be_restarted():
    server = NamedPipeServer(_endpoint(), lambda _: None)
    server.close()
    with pytest.raises(IPCError, match="closed"):
        server.start()


@pytest.mark.parametrize("peer", ["server", "client"])
def test_peer_process_sid_mismatch_fails_closed_and_closes_query_handle(peer):
    closed = []

    def peer_pid(handle, pointer):
        ctypes.cast(pointer, ctypes.POINTER(wintypes.DWORD)).contents.value = 123
        return True

    api = _Win32.__new__(_Win32)
    api.kernel = SimpleNamespace(
        GetNamedPipeServerProcessId=peer_pid,
        GetNamedPipeClientProcessId=peer_pid,
        OpenProcess=lambda access, inherit, pid: 456,
        CloseHandle=closed.append,
    )
    api.user_sid = lambda: "S-1-5-21-100"
    api.process_user_sid = lambda process: "S-1-5-21-200"
    with pytest.raises(IPCUnavailableError, match="not the current token user"):
        api.verify_peer_user(1, peer)
    assert closed == [456]


native = pytest.mark.skipif(os.name != "nt", reason="native Windows pipe security gate")


@pytest.fixture
def native_server():
    servers = []

    def create(handler, *, timeout=1):
        server = NamedPipeServer(_endpoint(), handler, io_timeout_seconds=timeout)
        try:
            server.start()
        except IPCUnavailableError as exc:
            if "Windows error 5)" in str(exc):
                pytest.skip(f"native pipe creation is restricted by the current token: {exc}")
            raise
        servers.append(server)
        return server

    yield create
    for server in servers:
        server.close()
        assert not server.running


@native
def test_native_roundtrip_reuses_instance_and_preserves_versions(native_server):
    received = []

    def handler(message):
        received.append(message)
        return ControlResponse(operation_id=message.operation_id, project_id=message.project_id,
                               project_version=message.expected_version + 1,
                               status="accepted", result={"payload": message.arguments})

    server = native_server(handler)
    for version in range(3):
        message = _message(project_id=uuid4(), expected_version=version,
                           arguments={"parts": ["x" * 4096] * 16})
        result = request(server.endpoint, message, 2)
        assert result.operation_id == message.operation_id
        assert result.project_version == version + 1
        assert result.result == {"payload": message.arguments}
    assert len(received) == 3


@native
def test_native_roundtrip_authenticates_both_connected_process_tokens(native_server, monkeypatch):
    verified = []
    original = _Win32.verify_peer_user

    def verify(api, handle, peer):
        original(api, handle, peer)
        verified.append(peer)

    monkeypatch.setattr(_Win32, "verify_peer_user", verify)
    server = native_server(lambda message: ControlResponse(
        operation_id=message.operation_id, status="completed"))
    assert request(server.endpoint, _message()).status == "completed"
    assert sorted(verified) == ["client", "server"]


@native
def test_idle_server_shutdown_releases_first_instance_without_waiting_for_io_deadline(native_server):
    server = native_server(lambda message: ControlResponse(
        operation_id=message.operation_id, status="completed"), timeout=300)
    started = time.monotonic()
    server.close()
    assert time.monotonic() - started < 1
    replacement = NamedPipeServer(server.endpoint, lambda message: ControlResponse(
        operation_id=message.operation_id, status="completed"))
    try:
        replacement.start()
        assert request(replacement.endpoint, _message()).status == "completed"
    finally:
        replacement.close()


@native
def test_untrusted_server_identity_is_rejected_before_request_is_sent(native_server, monkeypatch):
    received = []
    original = _Win32.verify_peer_user

    def verify(api, handle, peer):
        if peer == "server":
            raise IPCUnavailableError("named pipe peer is not the current token user")
        return original(api, handle, peer)

    monkeypatch.setattr(_Win32, "verify_peer_user", verify)
    server = native_server(lambda message: received.append(message))
    with pytest.raises(IPCUnavailableError, match="not the current token user"):
        request(server.endpoint, _message())
    assert received == []


class _Acl(ctypes.Structure):
    _fields_ = [("revision", ctypes.c_ubyte), ("reserved", ctypes.c_ubyte),
                ("size", ctypes.c_ushort), ("ace_count", ctypes.c_ushort),
                ("reserved2", ctypes.c_ushort)]


@native
def test_native_pipe_has_exact_token_user_protected_dacl(native_server):
    server = native_server(lambda message: ControlResponse(
        operation_id=message.operation_id, status="completed"))
    api = _Win32()
    api._bind(api.advapi, "GetSecurityInfo", [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD,
              ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
              ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)], wintypes.DWORD)
    api._bind(api.advapi, "GetSecurityDescriptorControl", [ctypes.c_void_p,
              ctypes.POINTER(ctypes.c_ushort), ctypes.POINTER(wintypes.DWORD)], wintypes.BOOL)
    api._bind(api.advapi, "GetAce", [ctypes.c_void_p, wintypes.DWORD,
              ctypes.POINTER(ctypes.c_void_p)], wintypes.BOOL)
    descriptor, dacl = ctypes.c_void_p(), ctypes.c_void_p()
    # SE_KERNEL_OBJECT, DACL_SECURITY_INFORMATION; READ_CONTROL is part of duplex access.
    assert api.advapi.GetSecurityInfo(server._handle, 6, 4, None, None,
                                     ctypes.byref(dacl), None, ctypes.byref(descriptor)) == 0
    try:
        control, revision = ctypes.c_ushort(), wintypes.DWORD()
        assert api.advapi.GetSecurityDescriptorControl(descriptor, ctypes.byref(control),
                                                       ctypes.byref(revision))
        assert control.value & 0x1000  # SE_DACL_PROTECTED
        assert dacl.value
        assert ctypes.cast(dacl, ctypes.POINTER(_Acl)).contents.ace_count == 1
        ace = ctypes.c_void_p()
        assert api.advapi.GetAce(dacl, 0, ctypes.byref(ace))
        assert ctypes.c_ubyte.from_address(ace.value).value == 0  # ACCESS_ALLOWED_ACE_TYPE
        assert ctypes.c_ubyte.from_address(ace.value + 1).value == 0  # no inheritance flags
        sid_text = ctypes.c_void_p()
        assert api.advapi.ConvertSidToStringSidW(ace.value + 8, ctypes.byref(sid_text))
        try:
            assert ctypes.wstring_at(sid_text) == api.user_sid()
        finally:
            api.kernel.LocalFree(sid_text)
    finally:
        api.kernel.LocalFree(descriptor)


@native
def test_existing_pipe_cannot_be_taken_over(native_server):
    server = native_server(lambda message: ControlResponse(
        operation_id=message.operation_id, status="completed"))
    competitor = NamedPipeServer(server.endpoint, lambda _: None)
    with pytest.raises(IPCUnavailableError, match="first-instance creation"):
        competitor.start()
    assert request(server.endpoint, _message()).status == "completed"


@native
def test_missing_owner_connect_timeout_is_bounded():
    started = time.monotonic()
    with pytest.raises(IPCConnectionTimeoutError, match="connection"):
        request(_endpoint(), _message(), 0.05)
    assert time.monotonic() - started < 1


@native
def test_slow_handler_client_times_out_and_command_is_not_retried(native_server):
    release = threading.Event()
    received = []

    def handler(message):
        received.append(message.operation_id)
        release.wait(1)
        return ControlResponse(operation_id=message.operation_id, status="completed")

    server = native_server(handler)
    message = _message(command="pause", project_id=uuid4())
    started = time.monotonic()
    try:
        with pytest.raises(IPCTimeoutError, match="I/O"):
            request(server.endpoint, message, 0.05)
        assert time.monotonic() - started < 1
        assert received == [message.operation_id]
    finally:
        release.set()


def _raw_client(api, endpoint):
    handle = api.kernel.CreateFileW(endpoint.name, 0x80000000 | 0x40000000, 0, None,
                                   3, 0x40000000 | 0x00100000 | 0x00010000, None)
    assert handle != api.INVALID_HANDLE_VALUE
    return handle


@native
@pytest.mark.parametrize("bad_frame", [
    struct.pack("!I", MAX_FRAME_BYTES + 1), struct.pack("!I", 0),
    struct.pack("!I", 2) + b"{}",
])
def test_native_malformed_client_does_not_dispatch_or_stop_owner(native_server, bad_frame):
    received = []

    def handler(message):
        received.append(message.operation_id)
        return ControlResponse(operation_id=message.operation_id, status="completed")

    server = native_server(handler, timeout=0.2)
    api = _Win32()
    handle = _raw_client(api, server.endpoint)
    try:
        deadline = time.monotonic() + 1
        api.write_all(handle, bad_frame, deadline)
        with pytest.raises(IPCUnavailableError):
            api.read_exact(handle, 1, deadline)
    finally:
        api.kernel.CloseHandle(handle)
    assert received == []
    assert request(server.endpoint, _message(), 1).status == "completed"
    assert len(received) == 1


@native
def test_native_silent_client_is_disconnected_by_read_deadline(native_server):
    server = native_server(lambda message: ControlResponse(
        operation_id=message.operation_id, status="completed"), timeout=0.05)
    api = _Win32()
    handle = _raw_client(api, server.endpoint)
    try:
        started = time.monotonic()
        with pytest.raises(IPCUnavailableError):
            api.read_exact(handle, 1, time.monotonic() + 1)
        assert time.monotonic() - started < 0.5
    finally:
        api.kernel.CloseHandle(handle)
    assert request(server.endpoint, _message(), 1).status == "completed"


@native
def test_handler_failure_and_unrelated_response_are_safe(native_server):
    def broken_handler(message):
        raise RuntimeError("credential private packet must not escape")

    server = native_server(broken_handler)
    result = request(server.endpoint, _message())
    assert result.status == "failed"
    assert result.error_type == "handler_error"
    assert result.result == {}
    server.close()
    unrelated = native_server(lambda message: ControlResponse(
        operation_id=uuid4(), status="completed"))
    assert request(unrelated.endpoint, _message()).error_type == "handler_error"
