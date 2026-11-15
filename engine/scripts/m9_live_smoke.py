"""Run the single explicitly authorized M9 Astra smoke call."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from localforge.config import SupervisorSettings
from localforge.context.bundle import build_context_bundle
from localforge.domain.attempt import FailureClass
from localforge.domain.project import (
    Project,
    ProjectProfile,
    ProjectStatus,
    SupervisorPolicySnapshot,
)
from localforge.domain.supervisor import EscalationTrigger, FailureSummary
from localforge.domain.task import (
    AcceptanceCriterion,
    Task,
    TaskContract,
    TaskKind,
    TaskStatus,
    ValidationPolicy,
)
from localforge.errors import SupervisorPolicyError, SupervisorProtocolError
from localforge.persistence.sqlite import SQLiteStore
from localforge.persistence.store import BudgetCaps, StateStore
from localforge.supervisor.budget import BudgetGovernor, UsageSettler
from localforge.supervisor.codex_subscription import (
    CodexExecTransport,
    CodexSubscriptionSupervisor,
)
from localforge.supervisor.packets import PacketBuilder
from localforge.supervisor.pricing import price_snapshot_from_settings

SHA1 = "a" * 40
SHA256 = "b" * 64


def main() -> int:
    settings = SupervisorSettings()
    transport = CodexExecTransport(
        command=settings.codex_command, run_root=Path("build/m9-codex-runs")
    )
    try:
        transport.validate_available()
    except (SupervisorPolicyError, SupervisorProtocolError) as exc:
        raise SystemExit(f"M9 subscription preflight blocked: {exc}") from exc
    evidence = Path("logs/m9-live-smoke.json")
    if evidence.exists():
        raise SystemExit("Live smoke already has evidence; inspect it before authorizing another call")
    run_id = uuid4()
    root = Path("build/m9-live-state") / str(run_id)
    root.mkdir(parents=True, exist_ok=True)
    database = SQLiteStore(root)
    try:
        store = StateStore(database)
        now = datetime.now(UTC)
        project_id, task_id = uuid4(), uuid4()
        project = Project(
            id=project_id, objective="Validate one bounded LocalForge supervisor decision",
            repository_path=str(Path.cwd()), profile=ProjectProfile.PYTHON_CLI,
            initial_sha=SHA1, integration_ref="refs/localforge/integration",
            integration_tip=SHA1, plan_version=1, architecture_hash=SHA256,
            policy_snapshot={"live_smoke": True},
            supervisor_policy=SupervisorPolicySnapshot(
                enabled=True, automatic=True,
                max_calls_per_project=settings.max_calls_per_project,
                max_input_tokens_per_call=settings.max_input_tokens_per_call,
                max_output_tokens_per_call=settings.max_output_tokens_per_call,
                max_project_cost_usd=settings.max_project_cost_usd,
            ),
            status=ProjectStatus.READY, version=0, created_at=now, updated_at=now,
        )
        contract = TaskContract(
            objective="Diagnose two distinct local failures",
            constraints=("Do not edit files or run commands.",),
            expected_output="One bounded supervisor decision",
        )
        criterion = AcceptanceCriterion(id="structured", description="Return the strict schema")
        task = Task(
            id=task_id, project_id=project_id, kind=TaskKind.IMPLEMENTATION,
            description="M9 live smoke", priority=1, contract=contract,
            acceptance_criteria=(criterion,), write_scope=("src",),
            validation_policy=ValidationPolicy(required_command_ids=("pytest",)),
            base_sha=SHA1, status=TaskStatus.BLOCKED, version=0,
        )
        store.create_project(project)
        store.create_task(task)
        context = build_context_bundle(
            source_revision=SHA1, selection_policy_version="m9-live-smoke",
            task_contract=contract, instruction_items=(), file_items=(), diff_items=(),
            test_items=(), previous_attempt_items=(), token_budget=2_000,
            estimated_tokens=100, omitted_item_hashes=(),
        )
        packet = PacketBuilder(max_input_tokens=settings.max_input_tokens_per_call).build(
            project_id=project_id, task_id=task_id,
            trigger=EscalationTrigger.REPEATED_DISTINCT_FAILURES,
            project_objective=project.objective, architecture_version=1,
            architecture_hash=SHA256, task_contract=contract,
            acceptance_criteria=(criterion,), dependency_integrated_shas=(),
            source_tree_sha=SHA1, candidate_sha=None, affected_files=(),
            bounded_context=context, diff="", failures=(
                FailureSummary(
                    failure_class=FailureClass.IMPLEMENTATION, fingerprint="1" * 64,
                    summary="First bounded local repair failed", bounded_output="failure one",
                ),
                FailureSummary(
                    failure_class=FailureClass.VERIFICATION, fingerprint="2" * 64,
                    summary="Second distinct repair failed", bounded_output="failure two",
                ),
            ), attempts=(), reviewer_diagnosis=None,
            question="Should local execution try one more bounded repair or require a human?",
        )
        price = price_snapshot_from_settings(settings)
        caps = BudgetCaps(
            max_calls_per_project=settings.max_calls_per_project,
            max_input_tokens_per_call=settings.max_input_tokens_per_call,
            max_output_tokens_per_call=settings.max_output_tokens_per_call,
            max_project_cost_microusd=round(settings.max_project_cost_usd * 1_000_000),
            max_global_cost_microusd_per_day=round(
                settings.max_global_cost_usd_per_day * 1_000_000
            ),
        )
        supervisor = CodexSubscriptionSupervisor(
            settings=settings,
            transport=transport,
            governor=BudgetGovernor(store, caps, price),
            settler=UsageSettler(store, price),
        )
        request_key = f"m9-live-{run_id}"
        output: dict = {
            "run_id": str(run_id),
            "state_root": root.as_posix(),
            "request_key": request_key,
            "provider": settings.provider,
            "status": "started",
            "packet_hash": packet.packet_hash,
            "price_snapshot": price.model_dump(mode="json"),
        }
        evidence.parent.mkdir(parents=True, exist_ok=True)
        # Exclusive marker survives a crash and prevents accidental duplicate smoke calls.
        with evidence.open("x", encoding="utf-8") as handle:
            handle.write(json.dumps(output, indent=2) + "\n")
        try:
            result = supervisor.decide(project, packet, request_key=request_key)
            output.update({
                "status": "passed", "response_id": result.response_id,
                "decision_kind": result.decision.decision_kind.value,
                "usage": result.usage.model_dump(mode="json"),
            })
        except Exception as exc:
            output.update({"status": "failed", "error_type": type(exc).__name__})
            raise
        finally:
            call = store.get_model_call_by_request_key(request_key)
            if call is not None:
                output["billing_state"] = call.billing_state.value
                output["ledger_usage"] = call.usage
            evidence.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(output, indent=2))
        return 0
    finally:
        database.close()


if __name__ == "__main__":
    raise SystemExit(main())
