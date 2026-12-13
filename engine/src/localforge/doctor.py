"""Read-only, bounded probes of trusted host development prerequisites.

This module never executes repository code, enables features, launches Sandbox,
downloads models, or calls an inference provider. Probes are fixed in this file.
The subprocess helper is private and is NOT the future worker tool executor.
"""

from __future__ import annotations

import csv
import io
import json
import os
import platform
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

OUTPUT_LIMIT = 32 * 1024
PROBE_TIMEOUT = 20
COMMON_CHECK_IDS = {
    "python", "host", "virtual_environment", "uv", "git", "rg", "dotnet",
    "nvcc", "cmake", "nvidia-smi", "windows_sandbox_feature",
}
WINDOWS_CHECK_IDS = COMMON_CHECK_IDS | {"msvc", "virtualization", "wsb"}


@dataclass
class Evidence:
    argv: list[str]
    cwd: str
    exit_code: int | None = None
    duration_ms: int = 0
    stdout: str = ""
    stderr: str = ""
    error: str | None = None
    timed_out: bool = False
    truncated: bool = False
    termination: str | None = None


@dataclass
class Check:
    id: str
    status: str
    summary: str
    action: str
    required_for: str
    facts: dict = field(default_factory=dict)
    evidence: list[Evidence] = field(default_factory=list)


def _terminate_process_tree(process: subprocess.Popen) -> str:
    """Best-effort bounded cleanup for a fixed trusted probe and its descendants."""
    if process.poll() is not None:
        return "already_exited"
    method = "direct_kill"
    if os.name == "nt":
        taskkill = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/taskkill.exe"
        if taskkill.is_file():
            try:
                subprocess.run(
                    [str(taskkill), "/PID", str(process.pid), "/T", "/F"],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, timeout=5, check=False,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                method = "taskkill_tree"
            except (OSError, subprocess.TimeoutExpired):
                method = "taskkill_failed_direct_kill"
    if process.poll() is None:
        process.kill()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        return method + "_wait_timeout"
    return method


def _drain(stream, buffer: bytearray, truncated: list[bool]) -> None:
    try:
        while chunk := stream.read(8192):
            remaining = OUTPUT_LIMIT - len(buffer)
            if remaining > 0:
                buffer.extend(chunk[:remaining])
            if len(chunk) > remaining:
                truncated[0] = True
    finally:
        stream.close()


def _probe(argv: list[str], timeout: float = PROBE_TIMEOUT) -> Evidence:
    """Actively drain output while retaining at most OUTPUT_LIMIT bytes per stream."""
    result = Evidence(argv=argv, cwd=tempfile.gettempdir())
    start = time.monotonic()
    process = None
    threads: list[threading.Thread] = []
    stdout, stderr = bytearray(), bytearray()
    truncated = [False]
    try:
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        process = subprocess.Popen(
            argv, cwd=result.cwd, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, shell=False,
            creationflags=flags,
        )
        assert process.stdout is not None and process.stderr is not None
        threads = [threading.Thread(target=_drain, args=(process.stdout, stdout, truncated), daemon=True),
                   threading.Thread(target=_drain, args=(process.stderr, stderr, truncated), daemon=True)]
        for thread in threads:
            thread.start()
        try:
            result.exit_code = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            result.timed_out = True
            result.error = "timeout"
            result.termination = _terminate_process_tree(process)
            result.exit_code = process.poll()
        except BaseException:
            result.termination = _terminate_process_tree(process)
            raise
    except OSError as exc:
        result.error = type(exc).__name__
        stderr.extend(str(exc).encode("utf-8", "replace")[:OUTPUT_LIMIT])
    finally:
        if process is not None and process.poll() is None:
            result.termination = _terminate_process_tree(process)
            result.exit_code = process.poll()
        for thread in threads:
            thread.join(timeout=5)
        if any(thread.is_alive() for thread in threads):
            result.error = result.error or "output_reader_timeout"
        result.stdout = stdout.decode("utf-8", "replace")
        result.stderr = stderr.decode("utf-8", "replace")
        result.truncated = truncated[0]
    result.duration_ms = round((time.monotonic() - start) * 1000)
    return result


def _good(result: Evidence) -> bool:
    return result.exit_code == 0 and not result.error and not result.timed_out and not result.truncated


def _python_check(version: tuple[int, ...], bits: int, machine: str) -> Check:
    valid = version >= (3, 12) and bits == 64 and machine.lower() in {"amd64", "x86_64"}
    return Check(
        "python", "pass" if valid else "block", "Python 3.12+ x64 runtime" if valid else "Unsupported Python runtime",
        "" if valid else "Use CPython 3.12 or newer, Windows x64, in a project virtual environment.", "M0",
        {"version": ".".join(map(str, version)), "bits": bits, "machine": machine, "executable": sys.executable},
    )


def _find_project_root(start: Path | None = None) -> Path | None:
    start = (start or Path.cwd()).resolve()
    return next((path for path in (start, *start.parents)
                 if (path / "pyproject.toml").is_file()), None)


def _environment_check(prefix: str, base_prefix: str, cwd: Path | None = None) -> Check:
    """Require the repository's own .venv, rather than accepting any virtualenv."""
    project_root = _find_project_root(cwd)
    expected = (project_root / ".venv").resolve() if project_root else None
    active = Path(prefix).resolve()
    valid = prefix != base_prefix and expected is not None and active == expected
    facts = {"prefix": str(active), "base_prefix": str(Path(base_prefix).resolve()),
             "project_root": str(project_root) if project_root else None,
             "expected_prefix": str(expected) if expected else None}
    return Check(
        "virtual_environment", "pass" if valid else "block",
        "Project virtual environment" if valid else "Project virtual environment is not active",
        "" if valid else "Run `uv sync --locked`, then use this repository's .venv Python.",
        "M0", facts,
    )


def _trusted_which(name: str) -> str | None:
    """Resolve host tools without Windows' implicit current-directory search."""
    if os.name != "nt":
        return shutil.which(name)
    project_root = _find_project_root()
    current_directory = Path.cwd().resolve()
    lowered = name.lower()
    if lowered in {"powershell", "powershell.exe"}:
        candidate = (Path(os.environ.get("SystemRoot", r"C:\Windows"))
                     / "System32/WindowsPowerShell/v1.0/powershell.exe")
        return str(candidate) if candidate.is_file() else None
    if lowered in {"uv", "uv.exe"} and project_root:
        candidate = project_root / ".tools/uv/bin/uv.exe"
        if candidate.is_file():
            return str(candidate.resolve())
    suffixes = [""] if Path(name).suffix else [part.lower() for part in
                                                os.environ.get("PATHEXT", ".COM;.EXE").split(";")]
    for raw_directory in os.environ.get("PATH", "").split(os.pathsep):
        if not raw_directory:
            continue
        try:
            directory = Path(raw_directory).resolve()
        except OSError:
            continue
        if directory == current_directory:
            continue
        if project_root and (directory == project_root or project_root in directory.parents):
            continue
        for suffix in suffixes:
            candidate = directory / (name if not suffix else name + suffix)
            if candidate.is_file():
                return str(candidate)
    return None


def _command_check(
    name: str, args: list[str], action: str, stage: str,
    runner: Callable = _probe, which: Callable = shutil.which,
    path: str | None = None,
) -> Check:
    executable = path or which(name)
    if not executable:
        return Check(name, "block", f"{name} was not found", action, stage)
    result = runner([executable, *args])
    ok = _good(result) and bool(result.stdout.strip() or result.stderr.strip())
    return Check(name, "pass" if ok else "block", f"{name} probe {'passed' if ok else 'failed'}",
                 "" if ok else action, stage, {"executable": executable}, [result])


def _dotnet_check(check: Check) -> Check:
    # `dotnet --info` can succeed when only a runtime is installed.
    if check.evidence and _good(check.evidence[0]):
        sdks = re.findall(r"^(\d+)\.\d+\.\d+[^\r\n]*", check.evidence[0].stdout, re.MULTILINE)
        if not any(int(major) >= 8 for major in sdks):
            check.status = "block"
            check.summary = ".NET SDK 8 or newer was not detected (a runtime is insufficient)"
            check.action = "Install a supported .NET SDK for the future guest-runner build, then rerun doctor."
    return check


def _gpu_check(check: Check) -> Check:
    if check.status != "pass":
        return check
    try:
        rows = list(csv.reader(io.StringIO(check.evidence[0].stdout)))
        gpus = []
        for row in rows:
            name, total, used, driver = [part.strip() for part in row]
            total_mib, used_mib = int(total), int(used)
            if not 0 <= used_mib <= total_mib or total_mib == 0:
                raise ValueError("Invalid memory values")
            gpus.append({"name": name, "total_mib": total_mib, "used_mib": used_mib,
                         "free_mib": total_mib - used_mib, "driver": driver})
        if not gpus:
            raise ValueError("No GPUs")
        check.facts["gpus"] = gpus
        check.status = "warn"
        check.summary = "GPU telemetry available; inference performance has not been qualified"
        check.action = "Qualify CUDA, model fit, and inference concurrency in M8; no performance is assumed."
    except (ValueError, csv.Error):
        check.status = "block"
        check.summary = "nvidia-smi output could not be validated"
        check.action = "Check the NVIDIA driver and rerun the fixed telemetry command shown in evidence."
    return check


_FEATURE_SCRIPT = """
$ErrorActionPreference = 'Stop'
try {
    $feature = Get-WindowsOptionalFeature -Online -FeatureName Containers-DisposableClientVM
    @{ state = $feature.State.ToString() } | ConvertTo-Json -Compress
} catch { [Console]::Error.WriteLine($_.Exception.Message); exit 1 }
"""

_HARDWARE_SCRIPT = """
$ErrorActionPreference = 'Stop'
try {
    $computer = Get-CimInstance Win32_ComputerSystem
    $cpu = @(Get-CimInstance Win32_Processor)
    $os = Get-CimInstance Win32_OperatingSystem
    @{
        os = $os.Caption; build = $os.BuildNumber
        ram_bytes = $computer.TotalPhysicalMemory
        cpu = @($cpu | ForEach-Object { $_.Name })
        hypervisor_present = [bool]$computer.HypervisorPresent
        firmware_virtualization = [bool]($cpu.Count -gt 0 -and @($cpu | Where-Object { -not $_.VirtualizationFirmwareEnabled }).Count -eq 0)
        slat = [bool]($cpu.Count -gt 0 -and @($cpu | Where-Object { -not $_.SecondLevelAddressTranslationExtensions }).Count -eq 0)
    } | ConvertTo-Json -Compress
} catch { [Console]::Error.WriteLine($_.Exception.Message); exit 1 }
"""


def _windows_probe(check_id: str, script: str, runner: Callable, which: Callable) -> Check:
    stage = "M6"
    powershell = which("powershell.exe")
    action = "Review the captured PowerShell error and rerun the fixed probe."
    if not powershell:
        return Check(check_id, "block", "Windows PowerShell not found", action, stage)
    result = runner([powershell, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command",
                     "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new();" + script])
    check = Check(check_id, "block", "Windows capability could not be inspected", action, stage, evidence=[result])
    if not _good(result):
        failure = (result.stderr + " " + (result.error or "")).lower()
        if "access denied" in failure or "access is denied" in failure or "requires elevation" in failure:
            check.action = "Rerun doctor from an elevated Windows terminal to inspect this capability."
        elif result.timed_out:
            check.action = "The fixed Windows probe timed out; check host management services and rerun doctor."
        return check
    try:
        facts = json.loads(result.stdout)
        if not isinstance(facts, dict):
            raise ValueError("Expected an object")
        check.facts = facts
        if check_id == "windows_sandbox_feature":
            valid = facts.get("state") == "Enabled"
            check.action = "Enable Windows Sandbox using the documented administrator step; reboot if requested."
            check.summary = f"Windows Sandbox feature state: {facts.get('state', 'unknown')}"
        else:
            # Hyper-V may hide firmware flags once running. Its presence is sufficient evidence.
            valid = facts.get("hypervisor_present") is True or (
                facts.get("firmware_virtualization") is True and facts.get("slat") is True)
            check.action = "Confirm firmware virtualization and SLAT, then enable them if supported."
            check.summary = "Hardware virtualization detected" if valid else "Hardware virtualization not established"
        check.status = "pass" if valid else "block"
        if valid:
            check.action = ""
    except (ValueError, TypeError):
        check.summary = "Windows probe returned invalid JSON"
    return check


def collect_report(*, runner: Callable = _probe, which: Callable | None = None,
                   system: str | None = None) -> dict:
    system = system or platform.system()
    which = which or _trusted_which
    checks = [_python_check(tuple(sys.version_info[:3]), struct.calcsize("P") * 8, platform.machine())]
    checks.append(Check("host", "pass" if system == "Windows" else "block", f"Host: {system}",
                        "" if system == "Windows" else "V0.1 requires a native Windows host.", "M0"))
    checks.append(_environment_check(sys.prefix, sys.base_prefix))
    for name, args, stage, action in (
        ("uv", ["--version"], "M0", "Install uv or add the workspace .tools/uv/bin directory to this session's PATH."),
        ("git", ["--version"], "M0", "Install Git for Windows and expose git.exe on PATH."),
        ("rg", ["--version"], "M0", "Install ripgrep and expose rg.exe on PATH."),
        ("dotnet", ["--list-sdks"], "M6", "Install a .NET SDK; the runtime alone cannot build the guest runner."),
        ("nvcc", ["--version"], "M8", "Install/locate CUDA 12.8 Update 1 and open its development environment. Qualify compatibility in M8."),
        ("cmake", ["--version"], "M8", "Expose CMake on PATH for the later llama.cpp source build."),
        ("nvidia-smi", ["--query-gpu=name,memory.total,memory.used,driver_version", "--format=csv,noheader,nounits"],
         "M8", "Check NVIDIA driver installation and nvidia-smi availability."),
    ):
        check = _command_check(name, args, action, stage, runner, which)
        if name == "dotnet":
            check = _dotnet_check(check)
        if name == "nvidia-smi":
            check = _gpu_check(check)
        checks.append(check)
    if system == "Windows":
        vswhere = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft Visual Studio/Installer/vswhere.exe"
        if vswhere.is_file():
            msvc = _command_check(
                "msvc", ["-latest", "-products", "*", "-requires", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                         "-find", r"VC\Tools\MSVC\**\bin\Hostx64\x64\cl.exe"],
                "Install Visual Studio C++ tools or repair vswhere discovery; verify CUDA compiler compatibility in M8.",
                "M8", runner, which, str(vswhere),
            )
        else:
            msvc = Check("msvc", "block", "Visual Studio installer discovery tool was not found",
                         "Install or repair Visual Studio Installer and the x64 C++ toolset.", "M8",
                         {"expected_vswhere": str(vswhere)})
        if msvc.status == "pass":
            compiler_paths = msvc.evidence[0].stdout.strip().splitlines()
            if not any(Path(path).is_file() for path in compiler_paths):
                msvc.status = "block"
                msvc.summary = "Visual Studio did not return an existing x64 compiler"
                msvc.action = "Install the Visual Studio x64 C++ toolset."
            else:
                msvc.status = "warn"
                msvc.summary = "x64 C++ compiler discovered; CUDA toolset compatibility requires M8 qualification"
                msvc.action = "Use a CUDA-supported MSVC toolset when building llama.cpp in M8."
        checks.extend([msvc,
                       _windows_probe("windows_sandbox_feature", _FEATURE_SCRIPT, runner, which),
                       _windows_probe("virtualization", _HARDWARE_SCRIPT, runner, which),
                       _command_check("wsb", ["--help"], "Install/update Windows Sandbox to provide wsb; doctor never launches a VM.",
                                      "M6", runner, which)])
    else:
        checks.append(Check("windows_sandbox_feature", "block", "Windows probes skipped on this host",
                            "Run on Windows; there is no host execution fallback.", "M6"))
    check_ids = [check.id for check in checks]
    expected_ids = WINDOWS_CHECK_IDS if system == "Windows" else COMMON_CHECK_IDS
    if len(check_ids) != len(set(check_ids)) or set(check_ids) != expected_ids:
        raise RuntimeError(f"Invalid prerequisite check inventory: {check_ids}")
    return {
        "schema_version": 1,
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "ready": not any(check.status == "block" for check in checks),
        "development_ready": not any(check.status == "block" and check.required_for == "M0" for check in checks),
        "checks": [asdict(check) for check in checks],
        "limitations": ["Tool discovery does not qualify inference or Sandbox execution.",
                        "Host probes only; no credentials, repository code, or model endpoints are accessed."],
    }
