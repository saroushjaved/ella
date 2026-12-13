"""Run M3 acceptance commands and preserve resumable local evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import signal
import shutil
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

LOG_LIMIT = 4 * 1024 * 1024
# Sanitized full-suite collection for M0-M3 on 2026-09-20. New tests may raise
# this count; removing coverage requires an intentional baseline update.
MIN_EXPECTED_TESTS = 227
ENVIRONMENT_KEYS_TO_REMOVE = frozenset({"COVERAGE_PROCESS_START"})
ENVIRONMENT_PREFIXES_TO_REMOVE = ("PYTEST_", "PYTHON")
REQUIRED_CONTRACT_KEYS = frozenset(
    {
        "exchange_limits",
        "fixed_path_attack_results",
        "git",
        "integration_transitions",
        "python",
        "schemas",
    }
)
REQUIRED_CONTRACT_MODELS = frozenset(
    {
        "CandidateCommit",
        "ExchangeManifest",
        "ImportedTree",
        "IntegrationRecord",
        "IntegrationResult",
        "RepositoryAdmission",
        "SnapshotEntry",
        "SnapshotManifest",
        "TrialCommit",
        "VerificationAttestation",
        "Workspace",
    }
)


def write_json_atomic(path: Path, value: object) -> None:
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(
            json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n"
        )
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def write_bytes_durable(path: Path, value: bytes) -> None:
    with path.open("wb") as stream:
        stream.write(value)
        stream.flush()
        os.fsync(stream.fileno())


def capture_stream(
    stream: object,
    path: Path,
    state: dict[str, bool],
    key: str,
    errors: list[dict[str, str]],
) -> None:
    retained = 0
    try:
        assert hasattr(stream, "read") and hasattr(stream, "close")
        with path.open("wb") as target:
            while chunk := stream.read(64 * 1024):  # type: ignore[attr-defined]
                remaining = max(LOG_LIMIT - retained, 0)
                if remaining:
                    kept = chunk[:remaining]
                    target.write(kept)
                    target.flush()
                    retained += len(kept)
                if len(chunk) > remaining:
                    state[key] = True
            target.flush()
            os.fsync(target.fileno())
    except Exception as exc:
        errors.append(
            {
                "stream": key.removesuffix("_truncated"),
                "error": type(exc).__name__,
                "detail": str(exc),
            }
        )
    finally:
        try:
            stream.close()  # type: ignore[attr-defined]
        except OSError:
            pass


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def junit_counts(path: Path) -> dict[str, int] | None:
    try:
        if not path.is_file() or path.stat().st_size == 0:
            return None
        root = ET.parse(path).getroot()
        root_name = root.tag.rsplit("}", 1)[-1]
        suites = [root] if root_name == "testsuite" else [
            child
            for child in root
            if child.tag.rsplit("}", 1)[-1] == "testsuite"
        ]
        if not suites:
            return None
        counts = {
            name: sum(int(suite.attrib.get(name, "0")) for suite in suites)
            for name in ("tests", "failures", "errors", "skipped")
        }
    except (ET.ParseError, OSError, TypeError, ValueError):
        return None
    return counts if all(value >= 0 for value in counts.values()) else None


def contract_metadata(path: Path) -> dict[str, object] | None:
    try:
        if not path.is_file() or path.stat().st_size == 0:
            return None
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        return None
    if (
        not isinstance(document, dict)
        or document.get("schema_version") != 1
        or document.get("milestone") != "M3"
        or not REQUIRED_CONTRACT_KEYS.issubset(document)
        or not all(
            isinstance(document[key], dict) and document[key]
            for key in REQUIRED_CONTRACT_KEYS
        )
    ):
        return None
    attacks = document["fixed_path_attack_results"]
    schemas = document["schemas"]
    git_evidence = document["git"]
    python_evidence = document["python"]
    if (
        not isinstance(attacks, dict)
        or len(attacks) < 12
        or any(result != "PathSecurityError" for result in attacks.values())
        or not isinstance(schemas, dict)
        or not REQUIRED_CONTRACT_MODELS.issubset(schemas)
        or not isinstance(git_evidence, dict)
        or not isinstance(git_evidence.get("executable"), str)
        or not git_evidence["executable"]
        or not isinstance(git_evidence.get("version"), str)
        or not git_evidence["version"]
        or not isinstance(python_evidence, dict)
        or not isinstance(python_evidence.get("version"), str)
        or not python_evidence["version"]
    ):
        return None
    return {
        "path": str(path),
        "sha256": sha256_file(path),
        "schema_count": len(schemas),
        "path_attack_count": len(attacks),
    }


def terminate_tree(process: subprocess.Popen[bytes]) -> str:
    if process.poll() is not None:
        return "already_exited"
    method = "kill"
    if os.name == "nt":
        taskkill = (
            Path(os.environ.get("SystemRoot", r"C:\Windows"))
            / "System32"
            / "taskkill.exe"
        )
        if taskkill.is_file():
            try:
                result = subprocess.run(
                    [str(taskkill), "/PID", str(process.pid), "/T", "/F"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=5,
                    check=False,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                if result.returncode == 0:
                    method = "taskkill_tree"
            except (OSError, subprocess.TimeoutExpired):
                pass
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
            method = "kill_process_group"
        except (OSError, ProcessLookupError):
            pass
    if process.poll() is None:
        try:
            process.kill()
        except OSError:
            pass
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        return "termination_incomplete"
    return method


def validation_environment(root: Path) -> tuple[dict[str, str], list[str]]:
    environment = os.environ.copy()
    removed = sorted(
        key
        for key in tuple(environment)
        if key.upper() in ENVIRONMENT_KEYS_TO_REMOVE
        or key.upper().startswith(ENVIRONMENT_PREFIXES_TO_REMOVE)
    )
    for key in removed:
        environment.pop(key, None)
    environment.update(
        {
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            "PYTHONHASHSEED": "0",
            "PYTHONIOENCODING": "utf-8",
            "PYTHONNOUSERSITE": "1",
            "PYTHONUNBUFFERED": "1",
            "PYTHONUTF8": "1",
            "SOURCE_DATE_EPOCH": "0",
            "UV_CACHE_DIR": str(root / ".cache" / "uv"),
            "UV_PYTHON_DOWNLOADS": "never",
        }
    )
    return environment, removed


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser()
    parser.add_argument("--log-dir", type=Path)
    args = parser.parse_args()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    log_dir = (args.log_dir or root / "logs" / "m3" / run_id).resolve()
    log_dir.mkdir(parents=True, exist_ok=False)

    uv = root / ".tools" / "uv" / "bin" / "uv.exe"
    environment, removed_environment_keys = validation_environment(root)
    repository_test_files = [
        str(path.relative_to(root))
        for path in sorted((root / "tests" / "repository").glob("test_*.py"))
    ]
    commands = (
        (
            "compile",
            [
                sys.executable,
                "-m",
                "compileall",
                "-q",
                "src",
                "tests/unit",
                "tests/persistence",
                "tests/repository/conftest.py",
                *repository_test_files,
                "scripts/export-m3-contracts.py",
                "scripts/validate-m3.py",
            ],
            180,
        ),
        (
            "contracts",
            [
                sys.executable,
                "scripts/export-m3-contracts.py",
                str(log_dir / "contracts.json"),
                str(log_dir / "contract-runtime"),
            ],
            180,
        ),
        (
            "tests",
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "-p",
                "no:cacheprovider",
                "--junitxml",
                str(log_dir / "tests.xml"),
            ],
            600,
        ),
        ("lock", [str(uv), "lock", "--check", "--offline"], 180),
        (
            "build",
            [
                str(uv),
                "build",
                "--wheel",
                "--offline",
                "--out-dir",
                str(log_dir / "packages"),
            ],
            300,
        ),
    )
    entries: list[dict[str, object]] = []
    pending: list[dict[str, object]] = []

    def checkpoint() -> None:
        write_json_atomic(
            log_dir / "commands.json",
            {
                "timestamp": run_id,
                "cwd": str(root),
                "environment_overrides": {
                    key: environment[key]
                    for key in (
                        "PYTEST_DISABLE_PLUGIN_AUTOLOAD",
                        "PYTHONHASHSEED",
                        "PYTHONIOENCODING",
                        "PYTHONNOUSERSITE",
                        "PYTHONUNBUFFERED",
                        "PYTHONUTF8",
                        "SOURCE_DATE_EPOCH",
                        "UV_CACHE_DIR",
                        "UV_PYTHON_DOWNLOADS",
                    )
                },
                "removed_environment_keys": removed_environment_keys,
                "planned_commands": [
                    {"name": name, "argv": argv, "timeout_seconds": timeout}
                    for name, argv, timeout in commands
                ],
                "commands": entries,
                "pending_processes": pending,
            },
        )

    checkpoint()
    for name, argv, timeout in commands:
        start = time.monotonic()
        stdout_path = log_dir / f"{name}.stdout.log"
        stderr_path = log_dir / f"{name}.stderr.log"
        write_bytes_durable(stdout_path, b"")
        write_bytes_durable(stderr_path, b"")
        executable = shutil.which(argv[0])
        exit_code: int | None = None
        error: str | None = None
        termination: str | None = None
        interrupted: BaseException | None = None
        process: subprocess.Popen[bytes] | None = None
        pending_record: dict[str, object] | None = None
        capture = {"stdout_truncated": False, "stderr_truncated": False}
        capture_errors: list[dict[str, str]] = []
        threads: list[threading.Thread] = []
        readers_stopped = True
        if executable is None:
            error = "executable_not_found"
            write_bytes_durable(
                stderr_path, f"Executable not found: {argv[0]}\n".encode()
            )
        else:
            try:
                process = subprocess.Popen(
                    [executable, *argv[1:]],
                    cwd=root,
                    env=environment,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    shell=False,
                    creationflags=(
                        subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                    ),
                    start_new_session=os.name != "nt",
                )
            except OSError as exc:
                error = type(exc).__name__
                write_bytes_durable(stderr_path, (str(exc) + "\n").encode("utf-8"))
            if process is not None:
                pending_record = {
                    "name": name,
                    "pid": process.pid,
                    "argv": argv,
                    "executable": executable,
                    "cwd": str(root),
                    "started_at": datetime.now(timezone.utc).isoformat(),
                    "stdout": str(stdout_path),
                    "stderr": str(stderr_path),
                }
                try:
                    pending.append(pending_record)
                    checkpoint()
                    if process.stdout is None or process.stderr is None:
                        raise RuntimeError("validation subprocess pipes were not created")
                    threads = [
                        threading.Thread(
                            target=capture_stream,
                            args=(
                                process.stdout,
                                stdout_path,
                                capture,
                                "stdout_truncated",
                                capture_errors,
                            ),
                            daemon=True,
                        ),
                        threading.Thread(
                            target=capture_stream,
                            args=(
                                process.stderr,
                                stderr_path,
                                capture,
                                "stderr_truncated",
                                capture_errors,
                            ),
                            daemon=True,
                        ),
                    ]
                    for thread in threads:
                        thread.start()
                    exit_code = process.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    error = "timeout"
                    termination = terminate_tree(process)
                    exit_code = process.poll()
                except BaseException as exc:
                    error = type(exc).__name__
                    interrupted = exc
                    termination = terminate_tree(process)
                    exit_code = process.poll()
                finally:
                    if process.poll() is None:
                        termination = terminate_tree(process)
                        exit_code = process.poll()
                    for thread in threads:
                        if thread.ident is not None:
                            thread.join(timeout=5)
                    live_readers = [thread for thread in threads if thread.is_alive()]
                    if live_readers:
                        error = error or "output_reader_timeout"
                        for pipe in (process.stdout, process.stderr):
                            try:
                                pipe.close()
                            except OSError:
                                pass
                        for thread in live_readers:
                            thread.join(timeout=1)
                    readers_stopped = not any(
                        thread.is_alive() for thread in threads
                    )

        capture_error_records = sorted(
            list(capture_errors),
            key=lambda item: (item["stream"], item["error"], item["detail"]),
        )
        if capture_error_records:
            error = error or "output_capture_error"
        entry = {
            "name": name,
            "argv": argv,
            "executable": executable,
            "cwd": str(root),
            "timeout_seconds": timeout,
            "exit_code": exit_code,
            "error": error,
            "termination": termination,
            "duration_ms": round((time.monotonic() - start) * 1000),
            "started_at": (
                pending_record["started_at"]
                if pending_record is not None
                else None
            ),
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "stdout": str(stdout_path),
            "stderr": str(stderr_path),
            **capture,
            "capture_errors": capture_error_records,
        }
        entries.append(entry)
        # First preserve a terminal entry while the durable pending record still
        # exists. Only the following checkpoint is allowed to clear it.
        checkpoint()
        evidence_complete = not capture_error_records and readers_stopped
        process_stopped = process is None or process.poll() is not None
        if pending_record is not None and evidence_complete and process_stopped:
            pending.remove(pending_record)
            checkpoint()
        print(f"{name}: exit={exit_code} error={error}", flush=True)
        if interrupted is not None:
            raise interrupted.with_traceback(interrupted.__traceback__)
        if not evidence_complete or not process_stopped:
            raise RuntimeError(f"could not preserve complete evidence for {name}")

    command_success = len(entries) == len(commands) and all(
        entry["exit_code"] == 0
        and entry["error"] is None
        and not entry["stdout_truncated"]
        and not entry["stderr_truncated"]
        for entry in entries
    )
    wheels = (
        sorted((log_dir / "packages").glob("*.whl"))
        if (log_dir / "packages").exists()
        else []
    )
    tests = junit_counts(log_dir / "tests.xml")
    tests_valid = (
        tests is not None
        and tests["tests"] >= MIN_EXPECTED_TESTS
        and tests["failures"] == 0
        and tests["errors"] == 0
    )
    contracts = contract_metadata(log_dir / "contracts.json")
    wheel_valid = len(wheels) == 1
    passed = (
        command_success
        and tests_valid
        and contracts is not None
        and wheel_valid
        and not pending
    )
    summary = {
        "milestone": "M3",
        "acceptance_passed": passed,
        "command_count": len(entries),
        "expected_command_count": len(commands),
        "command_success": command_success,
        "minimum_expected_tests": MIN_EXPECTED_TESTS,
        "tests": tests,
        "tests_valid": tests_valid,
        "contracts": contracts,
        "contracts_valid": contracts is not None,
        "wheel_count": len(wheels),
        "wheel_valid": wheel_valid,
        "wheel": (
            {"path": str(wheels[0]), "sha256": sha256_file(wheels[0])}
            if wheel_valid
            else None
        ),
        "pending_processes": pending,
        "log_directory": str(log_dir),
    }
    write_json_atomic(log_dir / "summary.json", summary)
    evidence_files = sorted(
        (
            path
            for path in log_dir.rglob("*")
            if path.is_file()
            and path.name not in {"sha256.json", "sha256.json.tmp"}
        ),
        key=lambda path: path.relative_to(log_dir).as_posix(),
    )
    hashes = {
        path.relative_to(log_dir).as_posix(): sha256_file(path)
        for path in evidence_files
    }
    write_json_atomic(log_dir / "sha256.json", hashes)
    print(json.dumps(summary, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
