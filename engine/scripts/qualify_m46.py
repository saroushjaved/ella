"""Fresh M46 qualification; fail closed before bounded local model trials."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from xml.etree import ElementTree

from localforge.benchmarks.harness import implementation_hash

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "fc1e3d62c727e2d375abacdbc9ed530db7be8aad3d3cc192660ddab349cda851"
PREFIX = "m11-v46-fresh-20261104-approved"
STATUS = ROOT / "logs" / f"{PREFIX}-status.json"
HISTORY = []


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def status(stage, **extra):
    record = dict(stage=stage, source_sha256=SOURCE,
        updated_at=datetime.now(UTC).isoformat(), cloud_calls_authorized=False,
        release_gate_passed=False, history=HISTORY, **extra)
    STATUS.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")


def run(stage, args, timeout=900):
    if implementation_hash() != SOURCE:
        raise RuntimeError("source changed")
    status(stage)
    log = ROOT / "logs" / f"{PREFIX}-{stage}.log"
    with log.open("xb") as output:
        result = subprocess.run(args, cwd=ROOT, stdout=output,
            stderr=subprocess.STDOUT, timeout=timeout, check=False)
    HISTORY.append(dict(stage=stage, command=args, exit_code=result.returncode,
        log=str(log.relative_to(ROOT)), sha256=digest(log)))
    if result.returncode:
        raise RuntimeError(f"{stage} exited {result.returncode}; see {log}")
    if implementation_hash() != SOURCE:
        raise RuntimeError("source changed during stage")


def main():
    if STATUS.exists():
        raise RuntimeError("fresh cohort already exists; inspect, do not reset")
    os.environ["UV_CACHE_DIR"] = str(ROOT / ".cache/uv")
    os.environ["UV_PYTHON_DOWNLOADS"] = "never"
    os.environ["SOURCE_DATE_EPOCH"] = "0"
    py = sys.executable
    xml = f"logs/{PREFIX}-full.xml"
    snapshot = ROOT / "build/m46-source-20261104-approved"
    snapshot.mkdir(exist_ok=False)
    for path in (ROOT / "src/localforge").rglob("*"):
        if path.is_file() and path.suffix in (".py", ".json"):
            target = snapshot / path.relative_to(ROOT / "src")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
    if implementation_hash(snapshot / "localforge") != SOURCE:
        raise RuntimeError("snapshot mismatch")
    run("full", [py, "-m", "pytest", "-q",
        "--basetemp=.test-tmp-m46-fresh-20261104-approved", f"--junitxml={xml}"], 1200)
    cases = ElementTree.parse(ROOT / xml).findall(".//testcase")
    if len(cases) < 1250 or any(c.find(tag) is not None for c in cases for tag in ("failure", "error")):
        raise RuntimeError("incomplete or failed regression")
    wheel = "build/m11-wheel-m46-20261104-approved/localforge-0.1.0.dev0-py3-none-any.whl"
    run("wheel", [str(ROOT / ".tools/uv/bin/uv.exe"), "build", "--wheel",
        "--offline", "--out-dir", "build/m11-wheel-m46-20261104-approved"])
    run("package", [py, "-I", "scripts/inspect_m11_wheel_m46.py", wheel])
    run("install", [py, "scripts/update_linux_manager.py", "--wheel", wheel])
    probe = "build/linux-vm/q46-20261104-approved"
    run("probes", [py, "scripts/qualify_linux_executor.py", "--root", probe])
    run("seal", [py, "scripts/seal_linux_qualification.py", "--root", probe,
        "--wheel", wheel, "--regression-xml", xml,
        "--regression-log", f"logs/{PREFIX}-full.log"])
    config = "docs/linux-executor-9b-qualification.toml"
    operation = "build/m46op-20261104-approved"
    run("operations", [py, "scripts/qualify_linux_benchmarks.py", "--root", operation,
        "--probe-root", probe, "--config", config, "--timeout-seconds", "7200"])
    run("pre-trial-audit", [py, "scripts/audit_linux_executor.py", "--config", config])
    status("application_qualified", wheel_sha256=digest(ROOT / wheel))
    try:
        run("local-trials", [py, "scripts/qualify_m39_repetitions.py",
            "--root", "build/m46candidate-20261104-approved", "--operations-evidence",
            operation + "/qualification.json", "--timeout-seconds", "7200"], 65400)
    finally:
        run("post-trial-audit", [py, "scripts/audit_linux_executor.py", "--config", config])
    summary = json.loads((ROOT / "build/m46candidate-20261104-approved/summary.json").read_bytes())
    status("trials_finished", successful_trials=summary.get("successful_trials"),
        live_model_qualified=False, summary="build/m46candidate-20261104-approved/summary.json")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        status("stopped", error=type(exc).__name__ + ": " + str(exc))
        raise

