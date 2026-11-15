"""Seal the single authorized V36 pilot without resolving its unknown call."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from localforge.benchmarks.harness import implementation_hash
from localforge.conductor.recovery_records import SandboxOwnershipRecord, read_record


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    assets = Path(__file__).resolve().parents[1]
    qualified = assets / "logs/m11-v36-qualification-20261101.json"
    prior = json.loads(qualified.read_bytes())
    assert implementation_hash() == prior["implementation_sha256"]
    for name, expected in prior["artifact_sha256"].items():
        assert digest(assets / name) == expected, name
    root = assets / "build/m36matrix1"
    summary = json.loads((root / "summary.json").read_bytes())
    assert summary["completed"] == 2 and len(summary["results"]) == 2
    trial = summary["results"][1]
    assert trial["trial"] == "expense_cli/w1-s1-r1-a1/r001"
    metrics = trial["metrics"]
    assert metrics["executor_sha256"] == prior["implementation_sha256"]
    assert metrics["settings_sha256"] == prior["settings_sha256"]
    assert metrics["supervisor_calls"] == 1 and not metrics["acceptance_success"]
    state = root / trial["trial"] / "state"
    db_snapshot = assets / "logs/m11-v36-pilot-state-20261101.sqlite3"
    assert not db_snapshot.exists()
    with sqlite3.connect((state / "localforge.sqlite3").as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        calls = [dict(row) for row in db.execute("SELECT * FROM model_calls WHERE role='supervisor'")]
        assert len(calls) == 1 and calls[0]["billing_state"] == "unknown"
        assert calls[0]["usage_json"] is None and calls[0]["provider_response_id"] is None
        assert db.execute("SELECT count(*) FROM supervised_repairs").fetchone()[0] == 0
        assert db.execute("SELECT status FROM projects").fetchone()[0] == "paused"
        tasks = dict(db.execute("SELECT status,count(*) FROM tasks GROUP BY status"))
        with sqlite3.connect(db_snapshot) as frozen:
            db.backup(frozen)
    owners = list(state.glob("projects/*/sandbox-runs/*/ownership.json"))
    assert owners and all(read_record(path, "sandbox_ownership", SandboxOwnershipRecord,
        state_root=path.parent.parent.parent).state == "stopped" for path in owners)
    audit_path = assets / "logs/m11-v36-post-pilot-audit-20261101.json"
    audit = json.loads(audit_path.read_bytes())
    assert audit["status"] == "passed" and not audit["remaining_containers"]
    assert audit["settings_sha256"] == prior["settings_sha256"]
    process_path = assets / "logs/m11-v36-post-pilot-processes-20261101.json"
    processes = json.loads(process_path.read_text(encoding="utf-8-sig"))
    assert not processes["processes"]
    snapshot = assets / "logs/m11-v36-pilot-summary-20261101.json"
    with snapshot.open("xb") as output:
        output.write((root / "summary.json").read_bytes())
    report = state / metrics["report_path"]
    assert digest(report) == metrics["report_sha256"]
    files = [qualified, db_snapshot, snapshot, audit_path, process_path, report,
        state.parent / "record.json", assets / "logs/m11-v36-guided-pilot-20261101.log",
        assets / "logs/m11-v36-pilot-authorization-20261101.json", Path(__file__).resolve(), *owners]
    files += [path for path in state.glob("projects/*/supervisor-records/**/*") if path.is_file()]
    files += list(state.glob("projects/*/model-audits/*.json"))
    files += list(state.glob("projects/*/repair-feedback/*.json"))
    record = {
        "schema_version": 1, "milestone": "M11", "status": "in_progress",
        "source_cohort": "v36-single-authorized-supervised-pilot",
        "updated_at": datetime.now(UTC).isoformat(),
        "implementation_sha256": prior["implementation_sha256"],
        "settings_sha256": prior["settings_sha256"],
        "approved_plan_sha256": prior["approved_plan_sha256"],
        "qualification_record": qualified.relative_to(assets).as_posix(),
        "quality_summary": summary, "task_statuses": tasks,
        "supervisor_calls": calls, "supervised_repair_authorizations": 0,
        "authorization": "used_once; no repeat or broader trial authorized",
        "billing_resolution": "unknown; reservation retained; no resend",
        "diagnostic_limitation": "V36 discarded subprocess failure details and ephemeral work files; the underlying transport failure cannot be determined from retained evidence",
        "release_gate_passed": False, "final_audit": audit, "process_inventory": processes,
        "owned_runs_stopped": len(owners),
        "artifact_sha256": {path.relative_to(assets).as_posix(): digest(path) for path in files},
        "exact_next_action": "Implement safe durable transport failure diagnostics with offline regressions as a new source cohort. Do not resend, settle or release the unresolved pilot call without verified provider evidence. Further cloud trials require separate explicit authorization.",
    }
    encoded = (json.dumps(record, indent=2) + "\n").encode()
    target = assets / "logs/m11-v36-pilot-result-20261101.json"
    with target.open("xb") as output:
        output.write(encoded)
    pointer = assets / "logs/m11-checkpoint-2026-10-26.json"
    pointer.write_bytes(encoded)
    print(json.dumps({"status": "single_pilot_sealed_unknown_fenced", "path": str(target),
        "sha256": digest(target), "owned_runs_stopped": len(owners)}))


if __name__ == "__main__":
    main()
