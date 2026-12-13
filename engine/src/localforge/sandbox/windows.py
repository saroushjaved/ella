"""Fail-closed Windows Sandbox CLI adapter; never runs checks on the host."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import threading
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from localforge.conductor.recovery_records import (
    SandboxOwnershipRecord,
    read_record,
    write_sandbox_ownership,
)
from localforge.errors import (
    SandboxProtocolError,
    SandboxUnavailableError,
)
from localforge.models import CancellationToken
from localforge.sandbox.protocol import (
    SandboxRequest,
    SandboxResult,
    parse_mailbox_json,
    validate_sandbox_result,
)
from localforge.sandbox.staging import PreparedSandboxRun
from localforge.security import read_verified_regular_file
from localforge.tools.workspace import WorkspaceLimits, scan_workspace


def sandbox_config_xml(prepared: PreparedSandboxRun) -> str:
    """Expose only immutable input while generated checks can run."""

    root = ElementTree.Element("Configuration")
    for name in (
        "vGPU",
        "Networking",
        "ClipboardRedirection",
        "AudioInput",
        "VideoInput",
        "PrinterRedirection",
    ):
        ElementTree.SubElement(root, name).text = "Disable"
    ElementTree.SubElement(root, "ProtectedClient").text = "Enable"
    ElementTree.SubElement(root, "MemoryInMB").text = str(
        max(prepared.request.limits.memory_mb + 1024, 2048)
    )
    folders = ElementTree.SubElement(root, "MappedFolders")
    folder = ElementTree.SubElement(folders, "MappedFolder")
    ElementTree.SubElement(folder, "HostFolder").text = str(prepared.input_root)
    ElementTree.SubElement(folder, "SandboxFolder").text = r"C:\LocalForgeInput"
    ElementTree.SubElement(folder, "ReadOnly").text = "true"
    return ElementTree.tostring(root, encoding="unicode", short_empty_elements=False)


def _parse_cli_json(output: bytes) -> Any:
    if not output or len(output) > 1024 * 1024:
        raise SandboxProtocolError("Windows Sandbox CLI JSON is empty or oversized")
    try:
        return json.loads(output.decode("utf-8"))
    except (UnicodeError, ValueError) as exc:
        raise SandboxProtocolError("Windows Sandbox CLI did not return JSON") from exc


def _listed_instances(document: Any) -> set[str]:
    """Accept the observed Store CLI inventory and the legacy test shape."""

    if isinstance(document, list):
        items = document
    elif isinstance(document, dict) and isinstance(document.get("sandboxes"), list):
        items = document["sandboxes"]
    elif isinstance(document, dict) and isinstance(document.get("WindowsSandboxEnvironments"), list):
        items = document["WindowsSandboxEnvironments"]
    else:
        raise SandboxProtocolError("Windows Sandbox list JSON shape is unqualified")
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            raise SandboxProtocolError("Windows Sandbox list entry is malformed")
        instance_id = item.get("Id", item.get("id"))
        if not isinstance(instance_id, str):
            raise SandboxProtocolError("Windows Sandbox list entry is malformed")
        seen.add(instance_id.lower())
    return seen


def _require_guest_success(document: Any) -> None:
    """The CLI can succeed while the command inside the guest fails."""
    if not isinstance(document, dict):
        raise SandboxProtocolError("Windows Sandbox guest exit reply is malformed")
    exit_code = document.get("ExitCode", document.get("exitCode"))
    if type(exit_code) is not int or exit_code < 0:
        raise SandboxProtocolError("Windows Sandbox guest exit reply is malformed")
    if exit_code != 0:
        raise SandboxProtocolError("Windows Sandbox guest command exited with a failure")


def sandbox_cli_path() -> Path:
    """Select only the Windows-owned CLI or the registered Store app alias."""

    system = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "wsb.exe"
    if system.is_file():
        return system
    return Path.home() / "AppData" / "Local" / "Microsoft" / "WindowsApps" / "wsb.exe"


class WindowsSandbox:
    """Run a fixed guest binary in one newly owned disposable Sandbox."""

    def __init__(
        self,
        *,
        prepared: PreparedSandboxRun,
        cli_path: Path | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.prepared = prepared
        self.cli_path = cli_path or sandbox_cli_path()
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self._owned = False
        self._ownership_lock = threading.Lock()
        self._log_lock = threading.Lock()
        self.cold_start_ms: int | None = None

    def _require_cli(self) -> None:
        cli = self.cli_path
        system = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "wsb.exe"
        alias = Path.home() / "AppData" / "Local" / "Microsoft" / "WindowsApps" / "wsb.exe"
        if not cli.is_absolute() or cli.resolve() not in (system.resolve(), alias.resolve()) or not cli.is_file():
            raise SandboxUnavailableError("Windows Sandbox CLI is unavailable at a trusted Windows path")

    def _cli(self, *args: str, timeout_seconds: int = 60) -> Any:
        self._require_cli()
        try:
            completed = subprocess.run(
                [str(self.cli_path), *args, "--raw"],
                shell=False,
                check=False,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=timeout_seconds,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise SandboxUnavailableError("Windows Sandbox CLI operation failed") from exc
        if len(completed.stdout) > 1024 * 1024 or len(completed.stderr) > 1024 * 1024:
            raise SandboxProtocolError("Windows Sandbox CLI output exceeded 1 MiB")
        record = {
            "operation": args[0] if args else "",
            "exit_code": completed.returncode,
            "stdout": completed.stdout.decode("utf-8", errors="replace"),
            "stderr": completed.stderr.decode("utf-8", errors="replace"),
        }
        with self._log_lock:
            with (self.prepared.run_root / "cli.ndjson").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record, sort_keys=True) + "\n")
        if completed.returncode != 0:
            raise SandboxUnavailableError(
                f"Windows Sandbox CLI exited with status {completed.returncode}"
            )
        # Store CLI 0.8.107.0 emits no body for a successful stop. Verify
        # disappearance from inventory before releasing ownership below.
        if args and args[0] in ("stop", "share") and not completed.stdout:
            return None
        return _parse_cli_json(completed.stdout)

    def _run_blocking(self, request: SandboxRequest, cancel: CancellationToken) -> SandboxResult:
        if request != self.prepared.request:
            raise SandboxProtocolError("Sandbox request differs from prepared input")
        cancel.raise_if_cancelled()
        instance_id = str(request.run_id)
        existing = _listed_instances(self._cli("list"))
        if instance_id.lower() in existing:
            raise SandboxProtocolError("Sandbox run ID already exists before start")
        config = sandbox_config_xml(self.prepared)
        (self.prepared.run_root / "sandbox.wsb").write_text(config, encoding="utf-8")
        write_sandbox_ownership(
            self.prepared.run_root,
            SandboxOwnershipRecord(
                run_id=request.run_id, session_id=request.session_id,
                attempt_id=request.attempt_id, request_hash=request.request_hash,
                state="start_reserved", created_at=self.clock(),
            ),
        )
        try:
            # The ID was absent before start, so reserve ownership before
            # interpreting start output. Even malformed CLI JSON cannot leave
            # an instance that this adapter then forgets to stop.
            with self._ownership_lock:
                self._owned = True
            start_clock = time.perf_counter_ns()
            self._cli("start", "--id", instance_id, "--config", config, timeout_seconds=180)
            self.cold_start_ms = (time.perf_counter_ns() - start_clock) // 1_000_000
            cancel.raise_if_cancelled()
            if instance_id.lower() not in _listed_instances(self._cli("list")):
                raise SandboxProtocolError("started Sandbox is absent from inventory")
            _require_guest_success(self._cli(
                "exec", "--id", instance_id,
                "--command", r"C:\LocalForgeInput\runner.exe",
                "--run-as", "System",
                "--working-directory", r"C:\LocalForgeInput",
                timeout_seconds=request.limits.wall_time_seconds + 180,
            ))
            cancel.raise_if_cancelled()
            self._cli(
                "share", "--id", instance_id,
                "--host-path", str(self.prepared.output_root),
                "--sandbox-path", r"C:\LocalForgeOutput",
                "--allow-write",
            )
            _require_guest_success(self._cli(
                "exec", "--id", instance_id,
                "--command", r"C:\LocalForgeInput\exporter.exe",
                "--run-as", "System",
                "--working-directory", r"C:\LocalForgeInput",
                timeout_seconds=180,
            ))
            cancel.raise_if_cancelled()
            result_path = self.prepared.output_root / "result.json"
            tree = scan_workspace(
                self.prepared.output_root,
                limits=WorkspaceLimits(max_files=1, max_file_bytes=request.limits.max_result_bytes, max_total_bytes=request.limits.max_result_bytes),
                allow_worktree_git_pointer=False,
            )
            if tuple(entry.path for entry in tree.files) != ("result.json",):
                raise SandboxProtocolError("Sandbox mailbox contains unexpected files")
            data, _, _ = read_verified_regular_file(
                result_path,
                trusted_root=self.prepared.output_root,
                max_bytes=request.limits.max_result_bytes,
            )
            result = parse_mailbox_json(data, SandboxResult)
            assert isinstance(result, SandboxResult)
            validate_sandbox_result(request, result, observed_at=self.clock())
            for expected, actual in zip(request.checks, result.commands, strict=True):
                if len(actual.stdout_base64) > (expected.max_stdout_bytes + 2) // 3 * 4:
                    raise SandboxProtocolError("Sandbox stdout exceeds protected command limit")
                if len(actual.stderr_base64) > (expected.max_stderr_bytes + 2) // 3 * 4:
                    raise SandboxProtocolError("Sandbox stderr exceeds protected command limit")
            return result
        finally:
            self._stop_owned()

    def _stop_owned(self) -> None:
        with self._ownership_lock:
            if self._owned:
                instance_id = str(self.prepared.request.run_id)
                self._cli("stop", "--id", instance_id, timeout_seconds=60)
                if instance_id.lower() in _listed_instances(self._cli("list")):
                    raise SandboxProtocolError("stopped Sandbox remains in inventory")
                ownership = read_record(
                    self.prepared.run_root / "ownership.json", "sandbox_ownership",
                    SandboxOwnershipRecord, state_root=self.prepared.run_root.parent.parent,
                )
                stopped = SandboxOwnershipRecord.model_validate({
                    **ownership.model_dump(), "state": "stopped",
                    "stopped_at": max(self.clock(), ownership.created_at),
                })
                write_sandbox_ownership(self.prepared.run_root, stopped, replace_started=True)
                self._owned = False

    def stop_recovered_owned(self) -> None:
        """Stop only an ID whose durable absence reservation matches input.

        The recovery service holds the state-root owner lock before calling
        this method. Inventory absence is also success: a crash may follow
        the guest stop but precede the durable stopped marker.
        """

        request = self.prepared.request
        root = self.prepared.run_root.parent.parent
        ownership = read_record(
            self.prepared.run_root / "ownership.json", "sandbox_ownership",
            SandboxOwnershipRecord, state_root=root,
        )
        if (
            ownership.run_id != request.run_id
            or ownership.session_id != request.session_id
            or ownership.attempt_id != request.attempt_id
            or ownership.request_hash != request.request_hash
        ):
            raise SandboxProtocolError("Sandbox ownership does not match staged request")
        if ownership.state == "stopped":
            return
        instance_id = str(request.run_id)
        if instance_id.lower() in _listed_instances(self._cli("list")):
            self._cli("stop", "--id", instance_id, timeout_seconds=60)
        if instance_id.lower() in _listed_instances(self._cli("list")):
            raise SandboxProtocolError("recovered Sandbox remains in inventory")
        stopped = SandboxOwnershipRecord.model_validate({
            **ownership.model_dump(), "state": "stopped",
            "stopped_at": max(self.clock(), ownership.created_at),
        })
        write_sandbox_ownership(self.prepared.run_root, stopped, replace_started=True)

    async def run(
        self,
        request: SandboxRequest,
        *,
        cancel: CancellationToken,
    ) -> SandboxResult:
        """Async boundary around CLI management; there is no host check executor."""

        from localforge.errors import SandboxCancelledError

        work = asyncio.create_task(asyncio.to_thread(self._run_blocking, request, cancel))
        cancelled = asyncio.create_task(cancel.wait())
        try:
            done, _ = await asyncio.wait(
                {work, cancelled}, return_when=asyncio.FIRST_COMPLETED
            )
            if cancelled in done:
                await asyncio.to_thread(self._stop_owned)
                try:
                    await asyncio.wait_for(work, timeout=120)
                except Exception:
                    pass
                raise SandboxCancelledError(cancelled.result())
            return work.result()
        except asyncio.CancelledError as exc:
            cancel.cancel("Sandbox task was cancelled")
            await asyncio.to_thread(self._stop_owned)
            try:
                await asyncio.wait_for(work, timeout=120)
            except Exception:
                pass
            raise SandboxCancelledError("Sandbox task was cancelled") from exc
        finally:
            cancelled.cancel()
            try:
                await cancelled
            except asyncio.CancelledError:
                pass
