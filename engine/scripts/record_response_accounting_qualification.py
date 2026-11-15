"""Seal V38 validation while retaining the unresolved V36 pilot as history."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from xml.etree import ElementTree

from localforge.benchmarks.harness import implementation_hash
from localforge.benchmarks.operations import operational_qualification
from localforge.config import Settings
from localforge.linux_executor.contracts import (
    load_identity,
    require_benchmark_qualification,
    require_qualification,
)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    assets = Path(__file__).resolve().parents[1]
    vm = assets / "build/linux-vm"
    source = implementation_hash()
    identity = load_identity(vm / "runtime/identity.json")
    require_qualification(vm, identity)
    op_path = assets / "build/m38op1/qualification.json"
    operation = json.loads(op_path.read_bytes())
    settings_hash = operation["settings_sha256"]
    assert operational_qualification(op_path, executor_sha256=source,
        settings_sha256=settings_hash, execution_backend="linux_docker")["passed"]
    require_benchmark_qualification(vm, executor_sha256=source, settings_sha256=settings_hash)
    pilot_path = assets / "logs/m11-v36-pilot-result-20261101.json"
    pilot = json.loads(pilot_path.read_bytes())
    for name, expected in pilot["artifact_sha256"].items():
        assert digest(assets / name) == expected, name
    historical_path = assets / "logs/m11-v37-historical-path-snapshots-20261101.json"
    historical = json.loads(historical_path.read_bytes())
    prior_path = assets / historical["checkpoint"]
    prior = json.loads(prior_path.read_bytes())
    for name, expected in prior["artifact_sha256"].items():
        assert digest(assets / historical["snapshots"].get(name, name)) == expected, name
    assert pilot["approved_plan_sha256"] == digest(assets / "docs/localforge-approved-plan.md")
    pilot_db = assets / "build/m36matrix1/expense_cli/w1-s1-r1-a1/r001/state/localforge.sqlite3"
    with sqlite3.connect(pilot_db.as_uri() + "?mode=ro", uri=True) as db:
        assert db.execute("SELECT billing_state FROM model_calls WHERE role='supervisor'").fetchall() == [("unknown",)]
        assert db.execute("SELECT count(*) FROM supervised_repairs").fetchone()[0] == 0
    suites = {}
    for name, xml in (("full", "m11-v38-full-20261101.xml"),
                      ("focused", "m11-v38-accounting-focused-final2-20261101.xml")):
        suite = ElementTree.parse(assets / "logs" / xml).find(".//testsuite")
        assert suite is not None and suite.attrib["errors"] == suite.attrib["failures"] == "0"
        suites[name] = suite.attrib
    wheel = assets / "build/m11-wheel-v38-20261101/localforge-0.1.0.dev0-py3-none-any.whl"
    assert digest(wheel) == identity.wheel_sha256
    with zipfile.ZipFile(wheel) as archive:
        modules = [name for name in archive.namelist() if name.endswith(".py")]
        assert all(archive.read(name) == (assets / "src" / name).read_bytes() for name in modules)
        assert len(modules) == 110
    assert not Settings.from_toml(assets / "docs/linux-executor.toml").supervisor.automatic
    assert Settings().supervisor.max_guided_repairs_per_task == 0
    audit_path = assets / "logs/m11-v38-final-audit-20261101.json"
    audit = json.loads(audit_path.read_bytes())
    assert audit["status"] == "passed" and not audit["remaining_containers"]
    process_path = assets / "logs/m11-v38-final-processes-20261101.json"
    processes = json.loads(process_path.read_text(encoding="utf-8-sig"))
    assert not processes["processes"]
    snapshots = []
    for name, original in (
        ("execution-attestation", vm / "qualification.json"),
        ("operation-pointer", vm / "benchmark-qualification.json"),
    ):
        target = assets / f"logs/m11-v38-{name}-snapshot-20261101.json"
        with target.open("xb") as output:
            output.write(original.read_bytes())
        snapshots.append(target)
    files = [pilot_path, op_path, wheel, vm / "q38-1/qualification.json", audit_path, process_path,
        assets / "docs/linux-executor-guided-pilot.toml", Path(__file__).resolve(),
        assets / "scripts/inspect_m11_wheel_v38.py", assets / "docs/m11-v38-response-accounting.md",
        *snapshots]
    files += [assets / "logs" / name for name in (
        "m11-v38-full-20261101.xml", "m11-v38-full-20261101.log",
        "m11-v38-accounting-focused-final2-20261101.xml", "m11-v38-accounting-focused-final2-20261101.log",
        "m11-v38-lint-final-20261101.log", "m11-v38-wheel-20261101.log",
        "m11-v38-package-20261101.log", "m11-v38-subscription-roundtrip2-20261101.log",
        "m11-v38-source-diff-20261101.json",
        "m11-v38-linux-update-20261101.log", "m11-v38-linux-qualification-20261101.log",
        "m11-v38-execution-seal-20261101.json", "m11-v38-linux-operations-20261101.log")]
    source_paths = [assets / name for name in (
        "src/localforge/supervisor/protocol.py", "src/localforge/supervisor/openai_responses.py",
        "src/localforge/supervisor/codex_subscription.py", "tests/m9/test_openai_responses.py", "tests/m9/test_codex_subscription.py")]
    for path in source_paths:
        target = assets / "build/m38-validation-source" / path.relative_to(assets)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as output:
            output.write(path.read_bytes())
        files.append(target)
    files += [historical_path, prior_path, *[assets / name for name in historical["snapshots"].values()]]
    files += [path for path in (assets / "build/m38-subscription-roundtrip2").iterdir() if path.is_file()]
    record = {
        "schema_version": 1, "milestone": "M11", "status": "in_progress",
        "source_cohort": "v38-verified-response-accounting-before-decision-validation",
        "updated_at": datetime.now(UTC).isoformat(), "implementation_sha256": source,
        "settings_sha256": settings_hash, "wheel_sha256": digest(wheel),
        "approved_plan_sha256": pilot["approved_plan_sha256"],
        "full_validation": suites["full"], "focused_validation": suites["focused"],
        "packaged_python_file_count": len(modules), "all_packaged_python_matches_source": True,
        "execution_qualification": "passed", "operational_qualification": "passed",
        "linux_identity": identity.model_dump(mode="json"),
        "cloud_calls_in_v38": 0, "quality_trials_in_v38": 0,
        "historical_v37_paths": historical_path.relative_to(assets).as_posix(),
        "historical_pilot": pilot_path.relative_to(assets).as_posix(),
        "historical_pilot_billing": "unknown; reservation retained; no resend",
        "historical_pilot_guided_repairs": 0, "single_pilot_authorization": "used",
        "final_audit": audit, "process_inventory": processes,
        "release_gate_passed": False,
        "release_blockers": ["representative_success_not_reproduced", "comparison_incomplete_or_unmeasured",
            "authorized_supervisor_pilot_outcome_unresolved"],
        "artifact_sha256": {path.relative_to(assets).as_posix(): digest(path) for path in files},
        "exact_next_action": "Proceed with the explicitly approved M39 9B/8K local profile qualification in logs/m11-m39-profile-authorization-20261101.json. Promote only after all agreed gates pass. Preserve the prior UNKNOWN fence; do not blindly settle, release or resend. No additional cloud inference is authorized. Representative acceptance, reproducibility and full comparisons remain open.",
    }
    encoded = (json.dumps(record, indent=2) + "\n").encode()
    target = assets / "logs/m11-v38-qualification-20261101.json"
    with target.open("xb") as output:
        output.write(encoded)
    (assets / "logs/m11-checkpoint-2026-10-26.json").write_bytes(encoded)
    print(json.dumps({"status": "response_accounting_qualified_no_cloud_calls",
        "path": str(target), "sha256": digest(target)}))


if __name__ == "__main__":
    main()
