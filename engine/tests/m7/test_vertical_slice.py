from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from localforge.conductor.feedback import feedback_path, previous_attempt_items
from localforge.conductor.reducer import PlanCompiler
from localforge.conductor.service import Conductor
from localforge.domain.attempt import AttemptStatus, FailureClass
from localforge.domain.project import (
    Project,
    ProjectProfile,
    ProjectStatus,
    SupervisorPolicySnapshot,
)
from localforge.domain.task import TaskStatus
from localforge.models import ScriptedInferenceProvider, ScriptedResponse
from localforge.models.protocol import PlanAction, PlanTaskDraft
from localforge.persistence.sqlite import SQLiteStore
from localforge.persistence.store import StateStore
from localforge.profiles import build_python_profile
from localforge.repository.exchange import SnapshotEntry
from localforge.repository.integration import (
    IntegrationState,
    IntegrationStore,
    VerificationAttestation,
    VerificationStatus,
)
from localforge.repository.manager import RepositoryManager
from localforge.sandbox import (
    SandboxCommandResult,
    SandboxCommandStatus,
    build_sandbox_result,
)
from localforge.scheduler import Scheduler
from localforge.tools import ToolExecutor
from localforge.tools.workspace import scan_workspace
from localforge.verification import Verifier


def _action(action: str, **fields: object) -> ScriptedResponse:
    return ScriptedResponse(json.dumps(
        {"schema_version": 1, "action": action, **fields},
        sort_keys=True, separators=(",", ":"),
    ))


def _git(root: Path, *args: str) -> str:
    environment = {key: value for key, value in os.environ.items()
                   if not key.upper().startswith("GIT_")}
    environment.update({
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0", "GIT_AUTHOR_NAME": "LocalForge Test",
        "GIT_AUTHOR_EMAIL": "localforge-test@localhost",
        "GIT_COMMITTER_NAME": "LocalForge Test",
        "GIT_COMMITTER_EMAIL": "localforge-test@localhost",
    })
    completed = subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True,
        check=True, timeout=30, env=environment,
    )
    return completed.stdout.strip()


@pytest.mark.parametrize(
    "check_outcome,pause_during,trial_failed",
    [("pass", False, False), ("fail", False, False),
     ("environment", False, False), ("pass", True, False),
     ("pass", False, True)],
    ids=["pass", "fail", "environment", "pause", "trial-rejected"],
)
def test_scripted_worker_sandbox_candidate_and_integration(
    tmp_path: Path, check_outcome: str, pause_during: bool, trial_failed: bool,
) -> None:
    repo = tmp_path / "repo"
    state = tmp_path / "state"
    repo.mkdir()
    state.mkdir()
    _git(repo, "init", "--quiet", "--initial-branch=main")
    (repo / "tracked.txt").write_text("original\n", encoding="utf-8")
    _git(repo, "add", "--", "tracked.txt")
    _git(repo, "commit", "--quiet", "-m", "initial")
    manager = RepositoryManager(repo, state)
    admission = manager.admit(create_repo=False, integration_ref="refs/localforge/integration")
    database = SQLiteStore(state / "database")
    try:
        store = StateStore(database)
        now = datetime.now(UTC)
        project = Project(
            id=uuid4(), objective="Create a Python CLI", repository_path=str(repo.resolve()),
            profile=ProjectProfile.PYTHON_CLI, initial_sha=admission.initial_sha,
            integration_ref="refs/localforge/integration",
            integration_tip=admission.initial_sha, plan_version=1,
            architecture_hash="a" * 64, policy_snapshot={},
            supervisor_policy=SupervisorPolicySnapshot(
                enabled=False, automatic=False, max_calls_per_project=0,
                max_input_tokens_per_call=1000, max_output_tokens_per_call=100,
                max_project_cost_usd=0,
            ),
            status=ProjectStatus.READY, version=0, created_at=now, updated_at=now,
        )
        store.create_project(project)
        profile = build_python_profile()
        plan = PlanAction(summary="one Python CLI", tasks=(PlanTaskDraft(
            key="cli", title="CLI and test", description="Create a tiny Python CLI",
            dependency_keys=(), write_scope=("src", "tests"),
            required_check_ids=("pytest",), priority=1,
        ),))
        compiled = PlanCompiler().compile(
            project, plan, allowed_check_ids=profile.command_ids,
        )
        task = compiled.tasks[0]
        store.create_task(task)
        runtime = state / "runtime"
        (runtime / "python").mkdir(parents=True)
        runtime_bytes = b"pinned fake runtime; never executed"
        (runtime / "python" / "python.exe").write_bytes(runtime_bytes)
        runner = state / "runner.exe"
        runner.write_bytes(b"pinned fake guest runner; never executed")
        sandbox_calls = []

        class FakeSandbox:
            async def run(self, request, *, cancel):
                sandbox_calls.append(request)
                assert not cancel.cancelled
                assert (state / "sandbox-runs" / str(request.run_id) / "input" /
                        "source" / "src" / "hello.py").exists()
                commands = []
                for check in request.checks:
                    output = b"1 passed\n"
                    command_status = {
                        "pass": SandboxCommandStatus.PASS,
                        "fail": SandboxCommandStatus.FAIL,
                        "environment": SandboxCommandStatus.ENVIRONMENT_ERROR,
                    }[check_outcome]
                    commands.append(SandboxCommandResult(
                        command_id=check.command_id,
                        status=command_status,
                        exit_code=(None if check_outcome == "environment"
                                   else 1 if check_outcome == "fail" else 0),
                        duration_ms=1,
                        stdout_base64=base64.b64encode(output).decode(),
                        stderr_base64="", stdout_sha256=hashlib.sha256(output).hexdigest(),
                        stderr_sha256=hashlib.sha256(b"").hexdigest(),
                        stdout_truncated=False, stderr_truncated=False,
                    ).model_dump(mode="json"))
                return build_sandbox_result(
                    run_id=request.run_id, operation_id=request.operation_id,
                    session_id=request.session_id, attempt_id=request.attempt_id,
                    nonce=request.nonce, request_hash=request.request_hash,
                    source_hash=request.source_hash, policy_hash=request.policy_hash,
                    environment_hash=request.environment_hash,
                    started_at=request.created_at, finished_at=request.created_at,
                    commands=tuple(commands), source_unchanged=True,
                    process_tree_stopped=True, error_class=None,
                )

        verifier = Verifier(
            state_root=state, runtime_root=runtime,
            environment_entries=(SnapshotEntry(
                path="python/python.exe", sha256=hashlib.sha256(runtime_bytes).hexdigest(),
                byte_length=len(runtime_bytes),
            ),),
            runner_path=runner,
            expected_runner_sha256=hashlib.sha256(runner.read_bytes()).hexdigest(),
            backend_factory=lambda prepared: FakeSandbox(),
        )

        class CheckDispatcher:
            async def dispatch(self, request):
                return {"accepted": True, "command_id": request.check.command_id}

        provider_holder = []
        prepared_holder = []

        def provider_factory(_task, _attempt):
            prepared = prepared_holder[0]
            source_hash = scan_workspace(prepared.worker_root).source_hash
            provider = ScriptedInferenceProvider((
                ScriptedResponse(
                    _action("tool", name="read_file", arguments={"path": "tracked.txt"}).content,
                    delay_seconds=0.5 if pause_during else 0,
                ),
                _action("tool", name="list_directory", arguments={"path": "."}),
                _action("tool", name="apply_patch", arguments={
                    "expected_source_hash": source_hash,
                    "edits": [
                        {"operation": "create", "path": "src/hello.py",
                         "content": "def main():\n    print('hello')\n\nif __name__ == '__main__':\n    main()\n"},
                        {"operation": "create", "path": "tests/test_hello.py",
                         "content": "from src.hello import main\n\ndef test_main(capsys):\n    main()\n    assert capsys.readouterr().out == 'hello\\n'\n"},
                    ],
                }),
                _action("tool", name="run_check", arguments={"command_id": "pytest"}),
                _action("complete", summary="Created CLI and test",
                        changed_paths=["src/hello.py", "tests/test_hello.py"],
                        requested_check_ids=["pytest"], risks=[]),
            ))
            provider_holder.append(provider)
            return provider

        def trial_verifier(trial):
            return VerificationAttestation(
                verification_id=uuid4(), integration_id=trial.integration_id,
                attempt_id=trial.attempt_id, trial_sha=trial.trial_sha,
                tree_sha=trial.tree_sha, status=(
                    VerificationStatus.FAILED if trial_failed else VerificationStatus.PASSED),
                policy_hash=profile.policy_hash, environment_hash="b" * 64,
                verified_at=datetime.now(UTC),
            )

        conductor = Conductor(
            store=store, manager=manager, verifier=verifier, profile=profile,
            provider_factory=provider_factory, trial_verifier=trial_verifier,
            tool_executor=ToolExecutor(check_dispatcher=CheckDispatcher()),
            state_root=state,
        )
        prepared = conductor.prepare(task)
        prepared_holder.append(prepared)
        if pause_during:
            async def pause_mid_worker():
                active = asyncio.create_task(conductor.run_one(project.id, prepared))
                for _ in range(1000):
                    if provider_holder and provider_holder[0].requests:
                        break
                    await asyncio.sleep(0.001)
                assert provider_holder and provider_holder[0].requests
                conductor.pause(project.id)
                return await active

            report = asyncio.run(pause_mid_worker())
            assert report is None
            assert store.get_project(project.id).status is ProjectStatus.PAUSING
            assert store.get_task(task.id).status is TaskStatus.PENDING
            assert store.get_attempt(prepared.ticket.attempt_id).status is AttemptStatus.INTERRUPTED
            assert sandbox_calls == []
            return
        report = asyncio.run(conductor.run_one(project.id, prepared))
        if check_outcome != "pass":
            assert report is None
            assert len(sandbox_calls) == 1
            assert store.get_task(task.id).status is TaskStatus.PENDING
            assert store.get_attempt(prepared.ticket.attempt_id).status is AttemptStatus.FAILED
            assert store.get_attempt(prepared.ticket.attempt_id).failure_class is (
                FailureClass.ENVIRONMENT if check_outcome == "environment"
                else FailureClass.VERIFICATION
            )
            assert manager.read_ref(project.integration_ref) == project.initial_sha
            return
        if trial_failed:
            assert report is None
            assert store.get_task(task.id).status is TaskStatus.PENDING
            settled = store.get_attempt(prepared.ticket.attempt_id)
            assert settled.status is AttemptStatus.PASSED
            assert settled.failure_class is FailureClass.INTEGRATION
            assert settled.failure_fingerprint is not None
            assert feedback_path(state, settled.id).is_file()
            assert manager.read_ref(project.integration_ref) == project.initial_sha
            row = database.fetch_one('SELECT id FROM integrations WHERE task_id=?', (str(task.id),))
            assert row is not None
            assert IntegrationStore(database).get(UUID(row['id'])).state is IntegrationState.REJECTED
            retry = conductor.prepare(store.get_task(task.id))
            claim = Scheduler(store, session_id=conductor.session_id,
                claim_inputs={task.id: retry.ticket}, logical_workers=1).claim_ready(project.id, 1)
            assert len(claim) == 1
            assert claim[0].kind.value == 'local_repair'
            assert claim[0].previous_attempt_id == settled.id
            assert 'integration' in previous_attempt_items(state, store, task, claim[0])[0].summary
            return
        assert report is not None
        assert report.command_ids == ("pytest",)
        assert len(sandbox_calls) == 1
        assert len(provider_holder[0].requests) == 5
        assert store.get_task(task.id).status is TaskStatus.INTEGRATED
        assert manager.read_ref(project.integration_ref) == report.integrated_sha
        assert report.candidate_sha != project.initial_sha
        assert _git(repo, "show", f"{report.integrated_sha}:src/hello.py").startswith("def main")
    finally:
        database.close()
