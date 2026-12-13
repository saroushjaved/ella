"""Run the fixed M0 acceptance commands and preserve a resumable local record.

Run with the project Python from the workspace root. This trusted development
script is not an agent tool. It never installs dependencies or contacts a model.
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from localforge.doctor import WINDOWS_CHECK_IDS, _terminate_process_tree


LOG_LIMIT = 1024 * 1024


def _write_json_atomic(path: Path, value: object) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def _capture_stream(stream, path: Path, state: dict, key: str) -> None:
    retained = 0
    with path.open("wb") as target:
        try:
            while chunk := stream.read(8192):
                remaining = LOG_LIMIT - retained
                if remaining > 0:
                    written = chunk[:remaining]
                    target.write(written)
                    retained += len(written)
                if len(chunk) > remaining:
                    state[key] = True
        finally:
            stream.close()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser()
    parser.add_argument("--log-dir", type=Path)
    args = parser.parse_args()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    log_dir = (args.log_dir or root / "logs" / "m0" / run_id).resolve()
    log_dir.mkdir(parents=True, exist_ok=False)
    path_prepend = [str(root / ".tools/uv/bin"), str(Path(sys.executable).parent)]
    os.environ["PATH"] = os.pathsep.join(path_prepend) + os.pathsep + os.environ["PATH"]
    os.environ["UV_CACHE_DIR"] = str(root / ".cache/uv")
    os.environ["UV_PYTHON_DOWNLOADS"] = "never"
    os.environ["SOURCE_DATE_EPOCH"] = "0"
    commands = [
        ("launcher", ["py", "-3.12", "--version"], False),
        ("python", [sys.executable, "--version"], True),
        ("uv", ["uv", "--version"], True),
        ("git", ["git", "--version"], True),
        ("rg", ["rg", "--version"], True),
        ("dotnet", ["dotnet", "--info"], False),
        ("gpu", ["nvidia-smi"], False),
        ("doctor", [sys.executable, "-m", "localforge", "doctor", "--output", str(log_dir / "doctor.json")], False),
        ("tests", [sys.executable, "-m", "pytest", "-q", "--junitxml", str(log_dir / "tests.xml")], True),
        ("lock", ["uv", "lock", "--check", "--offline"], True),
        ("build", ["uv", "build", "--wheel", "--offline", "--out-dir", str(log_dir / "packages")], True),
    ]
    entries = []
    pending = []

    def save():
        # Checkpoint between commands; a killed session leaves the last pending PID.
        record = {
            "timestamp": run_id,
            "cwd": str(root),
            "environment_overrides": {
                "PATH_prepend": path_prepend,
                "UV_CACHE_DIR": os.environ["UV_CACHE_DIR"],
                "UV_PYTHON_DOWNLOADS": os.environ["UV_PYTHON_DOWNLOADS"],
                "SOURCE_DATE_EPOCH": os.environ["SOURCE_DATE_EPOCH"],
            },
            "commands": entries,
            "pending_processes": pending,
        }
        _write_json_atomic(log_dir / "commands.json", record)

    save()
    for name, argv, required in commands:
        start = time.monotonic()
        out_path = log_dir / f"{name}.stdout.log"
        err_path = log_dir / f"{name}.stderr.log"
        executable = shutil.which(argv[0])
        exit_code, error, termination = None, None, None
        capture = {"stdout_truncated": False, "stderr_truncated": False}
        if executable is None:
            error = "executable_not_found"
            out_path.write_bytes(b"")
            err_path.write_text(f"Executable not found: {argv[0]}\n", encoding="utf-8")
        else:
            proc = None
            threads = []
            try:
                proc = subprocess.Popen(
                    [executable, *argv[1:]], cwd=root, stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, shell=False,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                )
                assert proc.stdout is not None and proc.stderr is not None
                threads = [
                    threading.Thread(target=_capture_stream,
                                     args=(proc.stdout, out_path, capture, "stdout_truncated"), daemon=True),
                    threading.Thread(target=_capture_stream,
                                     args=(proc.stderr, err_path, capture, "stderr_truncated"), daemon=True),
                ]
                for thread in threads:
                    thread.start()
                pending.append({
                    "name": name, "pid": proc.pid,
                    "started_at": datetime.now(timezone.utc).isoformat(),
                    "executable": executable, "argv": argv, "cwd": str(root),
                    "stdout": str(out_path), "stderr": str(err_path),
                })
                save()
                try:
                    exit_code = proc.wait(timeout=180)
                except subprocess.TimeoutExpired:
                    error = "timeout"
                    termination = _terminate_process_tree(proc)
                    exit_code = proc.poll()
                except BaseException:
                    termination = _terminate_process_tree(proc)
                    raise
            except OSError as exc:
                error = type(exc).__name__
                out_path.touch(exist_ok=True)
                err_path.write_text(str(exc), encoding="utf-8")
            finally:
                if proc is not None and proc.poll() is None:
                    termination = _terminate_process_tree(proc)
                    exit_code = proc.poll()
                for thread in threads:
                    thread.join(timeout=5)
                if any(thread.is_alive() for thread in threads):
                    error = error or "output_reader_timeout"
                pending.clear()
                save()
        entry = {"name": name, "argv": argv, "executable": executable, "cwd": str(root),
                 "exit_code": exit_code, "error": error, "required_for_code_acceptance": required,
                 "termination": termination, **capture,
                 "duration_ms": round((time.monotonic() - start) * 1000),
                 "stdout": str(out_path), "stderr": str(err_path)}
        entries.append(entry)
        save()
        print(f"{name}: exit={exit_code} error={error}", flush=True)
    try:
        report = json.loads((log_dir / "doctor.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        report = {}
    passed = all(e["exit_code"] == 0 and not e["error"] for e in entries if e["required_for_code_acceptance"])
    doctor_entry = next((entry for entry in entries if entry["name"] == "doctor"), {})
    expected_doctor_exit = 0 if report.get("ready") is True else 1
    doctor_completed = (doctor_entry.get("error") is None
                        and doctor_entry.get("exit_code") == expected_doctor_exit)
    report_ids = [check.get("id") for check in report.get("checks", [])]
    inventory_valid = (set(report_ids) == WINDOWS_CHECK_IDS
                       and len(report_ids) == len(set(report_ids)))
    passed = (passed and doctor_completed and inventory_valid
              and report.get("schema_version") == 1
              and report.get("development_ready") is True)
    summary = {"code_acceptance_passed": passed, "environment_ready": report.get("ready", False),
               "blocked_checks": [c["id"] for c in report.get("checks", []) if c["status"] == "block"],
               "pending_processes": pending, "log_directory": str(log_dir)}
    _write_json_atomic(log_dir / "summary.json", summary)
    hashes = {str(path.relative_to(log_dir)): _sha256_file(path)
              for path in log_dir.rglob("*")
              if path.is_file() and path.name not in {"sha256.json", "sha256.json.tmp"}}
    _write_json_atomic(log_dir / "sha256.json", hashes)
    print(json.dumps(summary, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
