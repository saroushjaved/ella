"""Pinned SSH stdio transport; no shell, forwarding, agent, or implicit trust."""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from pathlib import Path

from localforge.errors import SandboxProtocolError, SandboxUnavailableError
from localforge.linux_executor.contracts import LinuxConnection
from localforge.security import read_verified_regular_file


def ssh_argv(connection: LinuxConnection) -> list[str]:
    null = 'NUL' if os.name == 'nt' else '/dev/null'
    options = {'BatchMode': 'yes', 'IdentitiesOnly': 'yes', 'IdentityAgent': 'none',
        'StrictHostKeyChecking': 'yes', 'UserKnownHostsFile': connection.known_hosts_file,
        'GlobalKnownHostsFile': null, 'PasswordAuthentication': 'no',
        'KbdInteractiveAuthentication': 'no', 'ForwardAgent': 'no',
        'ClearAllForwardings': 'yes', 'RequestTTY': 'no', 'PermitLocalCommand': 'no',
        'ProxyCommand': 'none', 'ProxyJump': 'none', 'CanonicalizeHostname': 'no',
        'ConnectionAttempts': '1', 'ConnectTimeout': '10', 'ServerAliveInterval': '5',
        'ServerAliveCountMax': '3'}
    argv = [connection.ssh_path, '-F', null, '-T', '-p', str(connection.port),
            '-i', connection.identity_file]
    for key, value in options.items():
        argv.extend(['-o', f'{key}={value}'])
    return [*argv, connection.user + '@' + connection.host]


def capture_bounded(stream, maximum: int, output: bytearray, overflow: list[bool]) -> None:
    """Drain excess bytes so an untrusted output stream cannot deadlock cleanup."""
    while chunk := stream.read(65536):
        available = maximum - len(output)
        output.extend(chunk[:max(0, available)])
        if len(chunk) > available:
            overflow[0] = True


class SSHTransport:
    def __init__(self, connection: LinuxConnection):
        self.connection = connection

    def call(self, header: dict, *, archive: Path | None = None,
             timeout: float = 60, output_limit: int = 16 * 1024**2) -> bytes:
        connection = self.connection
        read_verified_regular_file(Path(connection.ssh_path), max_bytes=128 * 1024**2,
                                   expected_sha256=connection.ssh_sha256)
        read_verified_regular_file(Path(connection.known_hosts_file), max_bytes=64 * 1024,
                                   expected_sha256=connection.known_hosts_sha256)
        read_verified_regular_file(Path(connection.identity_file), max_bytes=64 * 1024)
        environment = {name: value for name, value in os.environ.items()
                       if name.upper() in {'SYSTEMROOT', 'WINDIR', 'PROGRAMDATA', 'TEMP', 'TMP', 'PATH'}}
        process = subprocess.Popen(ssh_argv(connection), stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=environment,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        stdout, stderr = bytearray(), bytearray()
        overflow = [False]
        writer_error = []

        def send():
            try:
                process.stdin.write(json.dumps(header, sort_keys=True, separators=(',', ':')).encode() + b'\n')
                if archive is not None:
                    with archive.open('rb') as stream:
                        while chunk := stream.read(65536):
                            process.stdin.write(chunk)
                process.stdin.close()
            except (OSError, ValueError) as exc:
                writer_error.append(exc)

        threads = [threading.Thread(target=send, daemon=True),
            threading.Thread(target=capture_bounded, args=(process.stdout, output_limit, stdout, overflow), daemon=True),
            threading.Thread(target=capture_bounded, args=(process.stderr, 65536, stderr, overflow), daemon=True)]
        for thread in threads:
            thread.start()
        deadline = time.monotonic() + timeout
        try:
            while process.poll() is None:
                if time.monotonic() >= deadline or overflow[0]:
                    raise SandboxUnavailableError('Linux management transport timed out or exceeded output bounds')
                time.sleep(.05)
            for thread in threads:
                thread.join(timeout=5)
            if any(thread.is_alive() for thread in threads):
                raise SandboxUnavailableError('Linux transport streams failed to drain')
            if overflow[0] or writer_error or process.returncode != 0:
                raise SandboxProtocolError('Linux management transport failed; no check success is inferred')
            return bytes(stdout)
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=10)
            for stream in (process.stdin, process.stdout, process.stderr):
                if stream is not None:
                    stream.close()
            for thread in threads:
                thread.join(timeout=5)
