"""Run M2 acceptance commands and preserve resumable local evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

LOG_LIMIT = 1024 * 1024


def write_json_atomic(path: Path, value: object) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def junit_counts(path: Path) -> dict[str, int] | None:
    if not path.exists():
        return None
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
    return {
        name: sum(int(suite.attrib.get(name, "0")) for suite in suites)
        for name in ("tests", "failures", "errors", "skipped")
    }


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser()
    parser.add_argument("--log-dir", type=Path)
    args = parser.parse_args()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    log_dir = (args.log_dir or root / "logs" / "m2" / run_id).resolve()
    log_dir.mkdir(parents=True, exist_ok=False)

    uv = root / ".tools" / "uv" / "bin" / "uv.exe"
    os.environ["UV_CACHE_DIR"] = str(root / ".cache" / "uv")
    os.environ["UV_PYTHON_DOWNLOADS"] = "never"
    os.environ["SOURCE_DATE_EPOCH"] = "0"
    commands = (
        (
            "compile",
            [
                sys.executable,
                "-m",
                "compileall",
                "-q",
                "src",
                "tests/persistence",
                "scripts/export-m2-schema.py",
                "scripts/validate-m2.py",
            ],
        ),
        (
            "schema",
            [
                sys.executable,
                "scripts/export-m2-schema.py",
                str(log_dir / "schema.json"),
                str(log_dir / "schema-state"),
            ],
        ),
        (
            "tests",
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "--junitxml",
                str(log_dir / "tests.xml"),
            ],
        ),
        ("lock", [str(uv), "lock", "--check", "--offline"]),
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
                    "UV_CACHE_DIR": os.environ["UV_CACHE_DIR"],
                    "UV_PYTHON_DOWNLOADS": os.environ["UV_PYTHON_DOWNLOADS"],
                    "SOURCE_DATE_EPOCH": os.environ["SOURCE_DATE_EPOCH"],
                },
                "commands": entries,
                "pending_processes": pending,
            },
        )

    checkpoint()
    for name, argv in commands:
        start = time.monotonic()
        stdout_path = log_dir / f"{name}.stdout.log"
        stderr_path = log_dir / f"{name}.stderr.log"
        executable = shutil.which(argv[0])
        if executable is None:
            exit_code = None
            error = "executable_not_found"
            stdout = b""
            stderr = f"Executable not found: {argv[0]}\n".encode()
        else:
            process = subprocess.Popen(
                [executable, *argv[1:]],
                cwd=root,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            pending.append(
                {
                    "name": name,
                    "pid": process.pid,
                    "argv": argv,
                    "cwd": str(root),
                    "started_at": datetime.now(timezone.utc).isoformat(),
                }
            )
            checkpoint()
            try:
                stdout, stderr = process.communicate(timeout=180)
                exit_code = process.returncode
                error = None
            except subprocess.TimeoutExpired:
                process.kill()
                stdout, stderr = process.communicate()
                exit_code = process.returncode
                error = "timeout"
            finally:
                pending.clear()
                checkpoint()
        stdout_truncated = len(stdout) > LOG_LIMIT
        stderr_truncated = len(stderr) > LOG_LIMIT
        stdout_path.write_bytes(stdout[:LOG_LIMIT])
        stderr_path.write_bytes(stderr[:LOG_LIMIT])
        entries.append(
            {
                "name": name,
                "argv": argv,
                "executable": executable,
                "cwd": str(root),
                "exit_code": exit_code,
                "error": error,
                "duration_ms": round((time.monotonic() - start) * 1000),
                "stdout": str(stdout_path),
                "stderr": str(stderr_path),
                "stdout_truncated": stdout_truncated,
                "stderr_truncated": stderr_truncated,
            }
        )
        checkpoint()
        print(f"{name}: exit={exit_code} error={error}", flush=True)

    passed = all(
        entry["exit_code"] == 0 and entry["error"] is None for entry in entries
    )
    wheels = (
        sorted((log_dir / "packages").glob("*.whl"))
        if (log_dir / "packages").exists()
        else []
    )
    summary = {
        "milestone": "M2",
        "acceptance_passed": passed,
        "command_count": len(entries),
        "tests": junit_counts(log_dir / "tests.xml"),
        "schema": {
            "path": str(log_dir / "schema.json"),
            "sha256": sha256_file(log_dir / "schema.json"),
        }
        if (log_dir / "schema.json").exists()
        else None,
        "wheel": (
            {"path": str(wheels[0]), "sha256": sha256_file(wheels[0])}
            if len(wheels) == 1
            else None
        ),
        "pending_processes": pending,
        "log_directory": str(log_dir),
    }
    write_json_atomic(log_dir / "summary.json", summary)
    hashes = {
        str(path.relative_to(log_dir)): sha256_file(path)
        for path in log_dir.rglob("*")
        if path.is_file() and path.name not in {"sha256.json", "sha256.json.tmp"}
    }
    write_json_atomic(log_dir / "sha256.json", hashes)
    print(json.dumps(summary, indent=2))
    return 0 if passed and len(wheels) == 1 else 1


if __name__ == "__main__":
    raise SystemExit(main())
