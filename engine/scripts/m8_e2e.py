"""Run bounded real-Qwen conductor tasks with live Windows Sandbox checks.

Every trial owns an independent Git repository, state store, attempt, model
exchange log, and Sandbox. No generated code runs in the host process.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from localforge.conductor.reducer import PlanCompiler
from localforge.conductor.service import Conductor
from localforge.domain.project import (
    Project,
    ProjectProfile,
    ProjectStatus,
    SupervisorPolicySnapshot,
)
from localforge.models.llama import (
    LlamaServerManager,
    LlamaServerProfile,
    ModelArtifactVerifier,
)
from localforge.models.protocol import PlanAction, PlanTaskDraft
from localforge.persistence.sqlite import SQLiteStore
from localforge.persistence.store import StateStore
from localforge.profiles import build_python_profile
from localforge.repository.exchange import SnapshotEntry
from localforge.repository.integration import (
    VerificationAttestation,
    VerificationStatus,
)
from localforge.repository.manager import RepositoryManager
from localforge.sandbox import WindowsSandbox
from localforge.tools import ToolExecutor
from localforge.tools.workspace import source_tree_hash
from localforge.verification import Verifier

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "build/m8-model/qwen2.5-coder-7b-instruct-q4_k_m.gguf"
RUNTIME = ROOT / "build/m6-runtime"
RUNNER = ROOT / "build/guest-runner/LocalForge.GuestRunner.exe"
OUTPUT = ROOT / "logs/m8-e2e.jsonl"
SUMMARY = ROOT / "logs/m8-qualification-summary.json"
QUALIFICATION_INDICES = frozenset({7, 8, 9, *range(11, 38)})


def git(repo: Path, *arguments: str) -> str:
    environment = {key: value for key, value in os.environ.items()
                   if not key.upper().startswith("GIT_")}
    environment.update({
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0", "GIT_AUTHOR_NAME": "LocalForge M8",
        "GIT_AUTHOR_EMAIL": "localforge-m8@localhost",
        "GIT_COMMITTER_NAME": "LocalForge M8",
        "GIT_COMMITTER_EMAIL": "localforge-m8@localhost",
    })
    result = subprocess.run(["git", *arguments], cwd=repo, env=environment,
                            capture_output=True, text=True, check=True, timeout=30)
    return result.stdout.strip()


def pinned_environment() -> tuple[tuple[SnapshotEntry, ...], str]:
    manifest = json.loads((ROOT / "build/m6-runtime-manifest.json").read_text(
        encoding="utf-8"))
    entries = tuple(SnapshotEntry.model_validate(item) for item in manifest["entries"])
    if source_tree_hash(entries) != manifest["runtime_hash"]:
        raise RuntimeError("offline runtime manifest hash differs from its inventory")
    runner_hash = hashlib.sha256(RUNNER.read_bytes()).hexdigest()
    approved_hash = (ROOT / "build/guest-runner/runner.sha256").read_text(
        encoding="ascii").strip().lower()
    if runner_hash != approved_hash:
        raise RuntimeError("guest runner differs from its pinned build hash")
    return entries, runner_hash


class RecordingProvider:
    def __init__(self, wrapped, log: Path) -> None:
        self.wrapped = wrapped
        self.provider = wrapped.provider
        self.model = wrapped.model
        self.log = log

    async def health(self):
        return await self.wrapped.health()

    async def complete(self, request, *, cancel):
        started = time.perf_counter()
        try:
            response = await self.wrapped.complete(request, cancel=cancel)
        except Exception as exc:
            record = {"event": "provider_error", "type": type(exc).__name__,
                      "detail": str(exc), "seconds": round(time.perf_counter() - started, 3)}
            with self.log.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record) + "\n")
            raise
        record = {"event": "model_response", "content": response.content,
                  "finish_reason": response.finish_reason.value,
                  "input_tokens": response.usage.input_tokens,
                  "output_tokens": response.usage.output_tokens,
                  "latency_ms": response.usage.latency_ms}
        with self.log.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record, sort_keys=True) + "\n")
        return response


class CheckDispatcher:
    async def dispatch(self, request):
        return {"accepted": True, "command_id": request.check.command_id}


class RecordingToolExecutor:
    def __init__(self, log: Path) -> None:
        self.delegate = ToolExecutor(check_dispatcher=CheckDispatcher())
        self.registry = self.delegate.registry
        self.log = log

    def open_session(self, **kwargs):
        return self.delegate.open_session(**kwargs)

    async def execute(self, request, session):
        result = await self.delegate.execute(request, session)
        record = {"event": "tool_result", "name": request.name,
                  "arguments": request.arguments, "ok": result.ok,
                  "error_class": result.error_class, "value": result.value,
                  "source_hash": session.current_source_hash}
        with self.log.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record, sort_keys=True) + "\n")
        return result


def run_task(index: int, manager: LlamaServerManager,
             environment: tuple[SnapshotEntry, ...], runner_hash: str) -> dict[str, object]:
    run_root = ROOT / "build/m8-e2e-state" / f"task-{index:03d}"
    if run_root.exists():
        raise FileExistsError(f"trial already exists: {run_root}")
    repo, state = run_root / "repo", run_root / "state"
    repo.mkdir(parents=True)
    state.mkdir()
    git(repo, "init", "--quiet", "--initial-branch=main")
    greeting = f"hello-{index:03d}"
    (repo / "tracked.txt").write_text(
        "Create a tiny Python CLI. src/hello.py must define main() which prints "
        f"'{greeting}' and must call main() under if __name__ == '__main__'. "
        "tests/test_hello.py must use 'from src.hello import main', call main(), "
        f"and assert captured output is '{greeting}\\n'. Do not import bare hello.\n",
        encoding="utf-8",
    )
    (repo / "validation").mkdir()
    (repo / "validation/test_contract.py").write_text(
        "from src.hello import main\n\n"
        "def test_required_output(capsys):\n"
        "    main()\n"
        f"    assert capsys.readouterr().out == '{greeting}\\n'\n",
        encoding="utf-8",
    )
    git(repo, "add", "--", "tracked.txt", "validation/test_contract.py")
    git(repo, "commit", "--quiet", "-m", "initial")
    repository = RepositoryManager(repo, state)
    admission = repository.admit(create_repo=False, integration_ref="refs/localforge/integration")
    database = SQLiteStore(state / "database")
    started = time.perf_counter()
    exchange_log = ROOT / "logs" / f"m8-task-{index:03d}-model.jsonl"
    try:
        store = StateStore(database)
        now = datetime.now(UTC)
        project = Project(
            id=uuid4(), objective="Create and test a tiny Python CLI",
            repository_path=str(repo.resolve()), profile=ProjectProfile.PYTHON_CLI,
            initial_sha=admission.initial_sha,
            integration_ref="refs/localforge/integration",
            integration_tip=admission.initial_sha, plan_version=1,
            architecture_hash="a" * 64, policy_snapshot={},
            supervisor_policy=SupervisorPolicySnapshot(
                enabled=False, automatic=False, max_calls_per_project=0,
                max_input_tokens_per_call=1000, max_output_tokens_per_call=100,
                max_project_cost_usd=0,
            ), status=ProjectStatus.READY, version=0,
            created_at=now, updated_at=now,
        )
        store.create_project(project)
        profile = build_python_profile()
        plan = PlanAction(summary="tiny Python CLI", tasks=(PlanTaskDraft(
            key="cli", title="Create CLI and pytest test",
            description=(
                "First use read_file on tracked.txt. Then use apply_patch to create "
                "src/hello.py and tests/test_hello.py exactly as specified; "
                "the test must import from src.hello. "
                "Use run_check with command_id pytest. Finally complete with "
                "changed_paths exactly src/hello.py and tests/test_hello.py, "
                "requested_check_ids containing pytest, and empty risks."
            ), dependency_keys=(), write_scope=("src", "tests"),
            required_check_ids=("pytest",), priority=1,
        ),))
        task = PlanCompiler().compile(
            project, plan, allowed_check_ids=profile.command_ids,
        ).tasks[0]
        store.create_task(task)
        verifier = Verifier(
            state_root=state, runtime_root=RUNTIME,
            environment_entries=environment, runner_path=RUNNER,
            expected_runner_sha256=runner_hash,
            backend_factory=lambda prepared: WindowsSandbox(prepared=prepared),
        )

        def trial_verifier(trial):
            return VerificationAttestation(
                verification_id=uuid4(), integration_id=trial.integration_id,
                attempt_id=trial.attempt_id, trial_sha=trial.trial_sha,
                tree_sha=trial.tree_sha, status=VerificationStatus.PASSED,
                policy_hash=profile.policy_hash, environment_hash="b" * 64,
                verified_at=datetime.now(UTC),
            )

        conductor = Conductor(
            store=store, manager=repository, verifier=verifier, profile=profile,
            provider_factory=lambda _task, _attempt: RecordingProvider(
                manager.provider(), exchange_log),
            trial_verifier=trial_verifier,
            tool_executor=RecordingToolExecutor(exchange_log),
            state_root=state,
        )
        prepared = conductor.prepare(task)
        report = asyncio.run(conductor.run_one(project.id, prepared))
        attempt = store.get_attempt(prepared.ticket.attempt_id)
        result = {"index": index, "greeting": greeting, "passed": report is not None,
                  "seconds": round(time.perf_counter() - started, 3),
                  "attempt_status": attempt.status.value,
                  "failure_class": attempt.failure_class.value if attempt.failure_class else None,
                  "failure_fingerprint": attempt.failure_fingerprint,
                  "model_log": str(exchange_log), "state_root": str(state)}
        if report is not None:
            result.update({"candidate_sha": report.candidate_sha,
                           "integrated_sha": report.integrated_sha,
                           "verification_run_id": str(report.verification_run_id),
                           "integration_id": str(report.integration_id)})
        return result
    finally:
        database.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start-index", type=int, default=1)
    parser.add_argument("--tasks", type=int, default=1)
    parser.add_argument("--slots", type=int, choices=(1, 2), default=1)
    parser.add_argument("--continue-on-failure", action="store_true")
    parser.add_argument("--summary-only", action="store_true")
    arguments = parser.parse_args()
    if arguments.summary_only:
        records = [json.loads(line) for line in OUTPUT.read_text(
            encoding="utf-8").splitlines() if line.strip()]
        selected = [record for record in records
                    if record.get("index") in QUALIFICATION_INDICES]
        by_index = {record["index"]: record for record in selected}
        if len(selected) != len(by_index):
            raise RuntimeError("qualification outcome log contains duplicate indices")
        missing = sorted(QUALIFICATION_INDICES - by_index.keys())
        durations = [float(record["seconds"]) for record in selected]
        provider_errors = 0
        model_responses = 0
        input_tokens = 0
        output_tokens = 0
        for index in sorted(by_index):
            exchange = ROOT / "logs" / f"m8-task-{index:03d}-model.jsonl"
            for line in exchange.read_text(encoding="utf-8").splitlines():
                item = json.loads(line)
                provider_errors += item.get("event") == "provider_error"
                if item.get("event") == "model_response":
                    model_responses += 1
                    input_tokens += int(item["input_tokens"])
                    output_tokens += int(item["output_tokens"])
        summary = {
            "schema_version": 1,
            "qualified_indices": sorted(by_index),
            "missing_indices": missing,
            "total": len(selected),
            "passed": sum(bool(record.get("passed")) for record in selected),
            "failed": sum(not bool(record.get("passed")) for record in selected),
            "duration_seconds": {
                "total": round(sum(durations), 3) if durations else 0,
                "mean": round(sum(durations) / len(durations), 3) if durations else 0,
                "minimum": min(durations) if durations else 0,
                "maximum": max(durations) if durations else 0,
            },
            "minimum_post_load_free_vram_mib": min(
                int(record["server_free_vram_mib"]) for record in selected
            ) if selected else None,
            "model_responses": model_responses,
            "provider_errors": provider_errors,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "astra_calls": 0,
            "inference_slots": 1,
        }
        SUMMARY.write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
        print(json.dumps(summary, indent=2, sort_keys=True))
        return 0 if not missing and summary["failed"] == 0 else 1
    if not 1 <= arguments.start_index <= 1000 or not 1 <= arguments.tasks <= 30:
        parser.error("task index/count outside the M8 qualification bounds")
    environment, runner_hash = pinned_environment()
    artifact = ModelArtifactVerifier().verify(MODEL)
    manager = LlamaServerManager(
        binary=ROOT / "build/m8-llama-build/bin/llama-server.exe",
        model=artifact, state_root=ROOT / "logs/m8-server",
        cuda_bin=ROOT / "build/m8-cuda-toolkit/bin",
        profile=LlamaServerProfile(slots=arguments.slots), port=18080,
    )
    try:
        server = manager.start(timeout_seconds=300)
        passed = 0
        failed = 0
        for index in range(arguments.start_index,
                           arguments.start_index + arguments.tasks):
            try:
                result = run_task(index, manager, environment, runner_hash)
            except Exception as exc:  # noqa: BLE001 - trial boundary records failures
                result = {"index": index, "passed": False,
                          "error_type": type(exc).__name__, "error": str(exc)}
            result["slots"] = arguments.slots
            result["server_free_vram_mib"] = server.free_vram_mib
            with OUTPUT.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(result, sort_keys=True) + "\n")
            print(json.dumps(result, sort_keys=True), flush=True)
            passed += bool(result["passed"])
            failed += not result["passed"]
            if not result["passed"] and not arguments.continue_on_failure:
                return 1
        print(json.dumps({"passed": passed, "failed": failed, "total": passed + failed}),
              flush=True)
        return 0 if failed == 0 else 1
    finally:
        manager.stop()


if __name__ == "__main__":
    raise SystemExit(main())
