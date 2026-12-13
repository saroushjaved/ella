"""Qualified runtime wiring with fake inference and fake guest execution only."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import subprocess
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from localforge.conductor import runtime as runtime_module
from localforge.conductor.control import ControlError, ControlService
from localforge.conductor.feedback import IntegrationCheckFailed
from localforge.conductor.owner_lock import StateRootOwner
from localforge.conductor.recovery_records import (
    SandboxOwnershipRecord,
    write_sandbox_ownership,
)
from localforge.conductor.runtime import LocalRuntimeFactory, ProjectRuntime
from localforge.config import (
    ContextSettings,
    ResponsesEndpoint,
    RuntimeSettings,
    Settings,
)
from localforge.domain.attempt import Attempt, AttemptKind, AttemptStatus
from localforge.domain.project import (
    Project,
    ProjectProfile,
    ProjectStatus,
    SupervisorPolicySnapshot,
)
from localforge.domain.task import (
    AcceptanceCriterion,
    Task,
    TaskContract,
    TaskKind,
    TaskStatus,
    ValidationPolicy,
)
from localforge.errors import LocalForgeError
from localforge.models import (
    CancellationToken,
    ScriptedInferenceProvider,
    ScriptedResponse,
)
from localforge.models.protocol import (
    MessageRole,
    ModelMessage,
    ModelRequest,
    ModelRole,
)
from localforge.observability.reports import ReportService
from localforge.persistence.sqlite import SQLiteStore
from localforge.persistence.store import StateStore
from localforge.profiles import build_python_profile
from localforge.repository.exchange import SnapshotEntry
from localforge.repository.integration import TrialCommit
from localforge.repository.integration import VerificationStatus as TrialStatus
from localforge.repository.manager import RepositoryManager
from localforge.sandbox import (
    SandboxCommandResult,
    SandboxCommandStatus,
    build_sandbox_result,
)
from localforge.tools import CheckDispatchRequest, ToolResult
from localforge.tools.workspace import scan_workspace, source_tree_hash


def _git(root: Path, *arguments: str) -> str:
    environment = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    environment.update({
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0", "GIT_AUTHOR_NAME": "LocalForge Test",
        "GIT_AUTHOR_EMAIL": "localforge-test@localhost", "GIT_COMMITTER_NAME": "LocalForge Test",
        "GIT_COMMITTER_EMAIL": "localforge-test@localhost",
    })
    return subprocess.run(["git", *arguments], cwd=root, capture_output=True,
                          text=True, check=True, timeout=30, env=environment).stdout.strip()


@pytest.fixture
def qualified_assets(tmp_path, monkeypatch):
    assets = tmp_path / "assets"
    entries = []
    for relative, content in [("python/python.exe", b"fake Python"), ("ruff/ruff.exe", b"fake Ruff")]:
        path = assets / "build/m6-runtime" / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        entries.append(SnapshotEntry(path=relative, byte_length=len(content), sha256=hashlib.sha256(content).hexdigest()))
    environment_hash = source_tree_hash(tuple(entries))
    manifest = {"entries": [item.model_dump(mode="json") for item in entries], "runtime_hash": environment_hash}
    (assets / "build/m6-runtime-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    runner = assets / "build/guest-runner/LocalForge.GuestRunner.exe"
    runner.parent.mkdir(parents=True)
    runner.write_bytes(b"fake runner, never executed")
    monkeypatch.setattr(runtime_module, "QUALIFIED_RUNTIME_HASH", environment_hash)
    monkeypatch.setattr(runtime_module, "QUALIFIED_RUNNER_HASH", hashlib.sha256(runner.read_bytes()).hexdigest())
    return assets


@pytest.fixture
def project_state(tmp_path_factory, qualified_assets):
    # Worktree paths include three UUID components; keep the test root short
    # enough to exercise verification independently of Git's Windows path limit.
    tmp_path = tmp_path_factory.mktemp("r")
    repository = tmp_path / "repository"
    repository.mkdir()
    _git(repository, "init", "--quiet", "--initial-branch=main")
    (repository / "tracked.py").write_text("print('protected source')\n", encoding="utf-8")
    _git(repository, "add", "--", "tracked.py")
    _git(repository, "commit", "--quiet", "-m", "initial")
    owner = StateRootOwner(tmp_path / "state").acquire()
    database = SQLiteStore(owner.state_root)
    store = StateStore(database)
    control = ControlService(store=store, owner=owner, settings=Settings())
    identity = uuid4()
    manager = RepositoryManager(repository, owner.state_root / "projects" / identity.hex)
    reference = f"refs/localforge/{identity.hex}/integration"
    admission = manager.admit(create_repo=False, integration_ref=reference)
    now = datetime.now(UTC)
    project = Project(
        id=identity, objective="Create a CLI secret=PRIVATE_OBJECTIVE", repository_path=str(repository),
        profile=ProjectProfile.PYTHON_CLI, initial_sha=admission.initial_sha,
        integration_ref=reference, integration_tip=admission.integration_tip, plan_version=1,
        architecture_hash="a" * 64, policy_snapshot={"python_policy_hash": build_python_profile().policy_hash},
        supervisor_policy=SupervisorPolicySnapshot(enabled=False, automatic=False,
            max_calls_per_project=0, max_input_tokens_per_call=1000, max_output_tokens_per_call=100,
            max_project_cost_usd=0.0),
        status=ProjectStatus.RUNNING, version=0, created_at=now, updated_at=now,
    )
    store.create_project(project)
    task = Task(
        id=uuid4(), project_id=identity, kind=TaskKind.IMPLEMENTATION, description="Create CLI",
        priority=1, contract=TaskContract(objective="Create CLI", expected_output="Passing tests"),
        acceptance_criteria=(AcceptanceCriterion(id="tests", description="Tests pass"),),
        write_scope=("src",), validation_policy=ValidationPolicy(required_command_ids=("pytest",)),
        base_sha=project.initial_sha, status=TaskStatus.PENDING, version=0,
    )
    store.create_task(task)
    attempt = Attempt(
        id=uuid4(), task_id=task.id, ordinal=1, kind=AttemptKind.INITIAL,
        base_sha=project.initial_sha, input_manifest_hash="b" * 64,
        workspace_path=str(owner.state_root / "test-attempt"), session_id=control.session_id,
        status=AttemptStatus.PASSED, created_at=now, started_at=now, finished_at=now,
    )
    store.create_attempt(attempt)
    with database.transaction() as tx:
        tx.execute("UPDATE tasks SET status='integrated',integrated_sha=?,active_attempt_id=NULL WHERE id=?",
                   (project.integration_tip, str(task.id)))
    yield SimpleNamespace(assets=qualified_assets, store=store, owner=owner, control=control,
                          project=project, task=store.get_task(task.id), attempt=attempt, repository=repository)
    database.close()
    owner.release()


@pytest.fixture
def fake_guest(monkeypatch):
    observed = SimpleNamespace(requests=[], prepared=[], status=SandboxCommandStatus.PASS, on_run=None)

    class FakeSandbox:
        def __init__(self, *, prepared):
            observed.prepared.append(prepared)

        async def run(self, request, *, cancel):
            cancel.raise_if_cancelled()
            observed.requests.append(request)
            if observed.on_run is not None:
                observed.on_run()
            private_output = b"secret=PRIVATE_GUEST_OUTPUT\n"
            commands = tuple(SandboxCommandResult(
                command_id=check.command_id, status=observed.status,
                exit_code=0 if observed.status is SandboxCommandStatus.PASS else 1,
                duration_ms=7, stdout_base64=base64.b64encode(private_output).decode(),
                stderr_base64="", stdout_sha256=hashlib.sha256(private_output).hexdigest(),
                stderr_sha256=hashlib.sha256(b"").hexdigest(), stdout_truncated=False, stderr_truncated=False,
            ).model_dump(mode="json") for check in request.checks)
            return build_sandbox_result(
                run_id=request.run_id, operation_id=request.operation_id, session_id=request.session_id,
                attempt_id=request.attempt_id, nonce=request.nonce, request_hash=request.request_hash,
                source_hash=request.source_hash, policy_hash=request.policy_hash,
                environment_hash=request.environment_hash, started_at=request.created_at,
                finished_at=request.created_at, commands=commands, source_unchanged=True,
                process_tree_stopped=True, error_class=None,
            )

    monkeypatch.setattr(runtime_module, "WindowsSandbox", FakeSandbox)
    return observed


def _runtime(state):
    runtime = ProjectRuntime(state.project, state.control, LocalRuntimeFactory(state.assets))
    runtime.manager.admit(create_repo=False, integration_ref=state.project.integration_ref,
                          expected_initial_sha=state.project.initial_sha,
                          expected_integration_tip=state.project.integration_tip)
    return runtime


def _trial(state):
    return TrialCommit(
        operation_id=uuid4(), integration_id=uuid4(), project_id=state.project.id,
        task_id=state.task.id, attempt_id=state.attempt.id, candidate_sha=state.project.initial_sha,
        expected_old_sha=state.project.initial_sha, trial_sha=state.project.integration_tip,
        tree_sha=_git(state.repository, "rev-parse", "HEAD^{tree}"), created_at=datetime.now(UTC),
    )


@pytest.mark.parametrize("passes", [True, False])
def test_trial_verifier_runs_protected_checks_on_exact_trial_tree(project_state, fake_guest, passes):
    runtime = _runtime(project_state)
    trial = _trial(project_state)
    fake_guest.status = SandboxCommandStatus.PASS if passes else SandboxCommandStatus.FAIL

    async def scenario():
        return await asyncio.to_thread(runtime.trial_verify, trial)

    if passes:
        attestation = asyncio.run(scenario())
    else:
        with pytest.raises(IntegrationCheckFailed) as failed:
            asyncio.run(scenario())
        assert failed.value.check_feedback['command_id'] in runtime.profile.command_ids
    request = fake_guest.requests[0]
    assert request.source_revision == trial.trial_sha and request.tree_sha == trial.tree_sha
    assert request.attempt_id == trial.attempt_id and request.session_id == runtime.session_id
    assert request.environment_hash == runtime_module.QUALIFIED_RUNTIME_HASH
    assert {check.command_id for check in request.checks} == set(runtime.profile.command_ids)
    if passes:
        assert attestation.trial_sha == trial.trial_sha and attestation.tree_sha == trial.tree_sha
        assert attestation.integration_id == trial.integration_id and attestation.attempt_id == trial.attempt_id
        assert attestation.environment_hash == request.environment_hash and attestation.policy_hash == runtime.profile.policy_hash
        assert attestation.status is TrialStatus.PASSED
    source = fake_guest.prepared[0].input_root / "source"
    assert (source / "tracked.py").read_text(encoding="utf-8") == "print('protected source')\n"
    assert not (source / ".git").exists()


@pytest.mark.parametrize("field,value", [
    ("attempt_id", uuid4()), ("source_tree_sha", "c" * 40),
    ("policy_hash", "d" * 64), ("environment_image_hash", "e" * 64),
])
def test_trial_attestation_refuses_result_with_wrong_binding(project_state, fake_guest, field, value):
    runtime = _runtime(project_state)
    trusted = runtime.verifier

    class WrongResult:
        async def verify(self, **arguments):
            result = await trusted.verify(**arguments)
            return result.model_copy(update={field: value})

    runtime.verifier = WrongResult()

    async def scenario():
        with pytest.raises(LocalForgeError):
            await asyncio.to_thread(runtime.trial_verify, _trial(project_state))

    asyncio.run(scenario())


def test_trial_for_another_project_is_rejected_before_guest_work(project_state, fake_guest):
    runtime = _runtime(project_state)
    trial = _trial(project_state).model_copy(update={"project_id": uuid4()})

    async def scenario():
        with pytest.raises(LocalForgeError):
            await asyncio.to_thread(runtime.trial_verify, trial)

    asyncio.run(scenario())
    assert not fake_guest.requests


def test_final_verification_uses_passed_attempt_after_active_attempt_is_cleared(project_state, fake_guest):
    runtime = _runtime(project_state)
    assert project_state.task.active_attempt_id is None
    assert asyncio.run(runtime.final_verify(project_state.project))
    assert fake_guest.requests[0].attempt_id == project_state.attempt.id
    assert fake_guest.requests[0].source_revision == project_state.project.integration_tip


@pytest.mark.parametrize("field,value", [
    ("attempt_id", uuid4()), ("source_tree_sha", "c" * 40),
    ("policy_hash", "d" * 64), ("environment_image_hash", "e" * 64),
])
def test_final_verification_refuses_result_with_wrong_binding(project_state, fake_guest, field, value):
    runtime = _runtime(project_state)
    trusted = runtime.verifier

    class WrongResult:
        async def verify(self, **arguments):
            result = await trusted.verify(**arguments)
            return result.model_copy(update={field: value})

    runtime.verifier = WrongResult()
    with pytest.raises(LocalForgeError):
        asyncio.run(runtime.final_verify(project_state.project))


@pytest.mark.parametrize("during", [False, True])
def test_final_verification_fences_authoritative_ref_movement(project_state, fake_guest, during):
    runtime = _runtime(project_state)
    tree = _git(project_state.repository, "rev-parse", "HEAD^{tree}")
    changed = _git(project_state.repository, "commit-tree", tree,
                   "-p", project_state.project.initial_sha, "-m", "Unrelated publication")

    def move_ref():
        _git(project_state.repository, "update-ref", project_state.project.integration_ref, changed)

    if during:
        fake_guest.on_run = move_ref
    else:
        move_ref()
    with pytest.raises(LocalForgeError):
        asyncio.run(runtime.final_verify(project_state.project))
    assert len(fake_guest.requests) == (1 if during else 0)


def test_verification_events_record_hashes_without_guest_output(project_state, fake_guest):
    runtime = _runtime(project_state)
    asyncio.run(asyncio.to_thread(runtime.trial_verify, _trial(project_state)))
    row = project_state.store.database.fetch_one(
        "SELECT * FROM events WHERE event_type='verification_completed' AND project_id=?",
        (str(project_state.project.id),),
    )
    assert row["redacted"] == 1 and row["attempt_id"] == str(project_state.attempt.id)
    assert "PRIVATE" not in row["payload_json"]
    payload = json.loads(row["payload_json"])
    assert payload["run_id"] == str(fake_guest.requests[0].run_id)
    assert payload["commands"][0]["stdout"]["content_hash"] == hashlib.sha256(b"secret=PRIVATE_GUEST_OUTPUT\n").hexdigest()
    artifact = payload["commands"][0]["stdout"]
    artifact_path = project_state.owner.state_root / artifact["relative_path"]
    assert artifact_path.is_file()
    assert hashlib.sha256(artifact_path.read_bytes()).hexdigest() == artifact["content_hash"]
    assert artifact["relative_path"].startswith(f"projects/{project_state.project.id.hex}/artifacts/")
    report = ReportService(project_state.store, project_state.owner.state_root).status(project_state.project.id)
    assert report.verification.total == 1
    assert report.verification_results[0].commands[0].stdout is not None


def test_provider_wrapper_preserves_neutral_protocol_and_redacts_usage_event(project_state, monkeypatch):
    runtime = _runtime(project_state)
    provider = ScriptedInferenceProvider([ScriptedResponse("PRIVATE_RESPONSE", input_tokens=20,
        output_tokens=5, cached_tokens=3, cache_write_tokens=2)], provider="fake_local", model="fake_model")
    runtime.shared.server = SimpleNamespace(provider=lambda: provider)
    counted = []

    async def count_tokens(messages):
        counted.append(messages)
        return 20

    monkeypatch.setattr(runtime.shared, "count_input_tokens", count_tokens)
    wrapped = runtime.provider(project_state.task, project_state.attempt)
    request = ModelRequest(
        call_id=uuid4(), operation_id=uuid4(), session_id=project_state.control.session_id,
        attempt_id=project_state.attempt.id, role=ModelRole.WORKER, provider=provider.provider,
        model=provider.model, source_hash="a" * 64, context_hash="b" * 64,
        prompt_version="test", messages=(ModelMessage(role=MessageRole.SYSTEM, content="PRIVATE_SYSTEM"),
            ModelMessage(role=MessageRole.USER, content="PRIVATE_USER")), response_schema={},
        estimated_input_tokens=20, max_input_tokens=100, max_output_tokens=20,
    )

    async def scenario():
        assert (await wrapped.health()).provider == "fake_local"
        return await wrapped.complete(request, cancel=CancellationToken())

    result = asyncio.run(scenario())
    assert len(provider.requests) == 1 and result.content == "PRIVATE_RESPONSE"
    assert counted == [request.messages] and provider.requests[0].messages == request.messages
    assert provider.requests[0].call_id == request.call_id
    assert provider.requests[0].source_hash == request.source_hash and provider.requests[0].context_hash == request.context_hash
    assert provider.requests[0].max_input_tokens == project_state.control.settings.context.worker_input_tokens
    row = project_state.store.database.fetch_one("SELECT * FROM events WHERE event_type='local_model_usage'")
    assert row["redacted"] == 1 and row["task_id"] == str(project_state.task.id)
    payload = json.loads(row["payload_json"])
    assert payload["input_tokens"] == 20 and payload["output_tokens"] == 5 and payload["cached_tokens"] == 3
    assert payload["estimated_cost_usd"] == 0.0 and "PRIVATE" not in row["payload_json"]
    assert project_state.store.database.fetch_one("SELECT count(*) FROM model_calls")[0] == 0


def test_runtime_manifest_pin_is_checked_before_any_model_start(project_state, monkeypatch):
    manifest_path = project_state.assets / "build/m6-runtime-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["runtime_hash"] = "f" * 64
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    started = []
    monkeypatch.setattr(runtime_module, "LlamaServerManager", lambda **kwargs: started.append(kwargs))
    with pytest.raises(ControlError, match="sandbox_runtime_unqualified"):
        _runtime(project_state)
    assert not started


def test_local_server_binary_pin_rejects_before_model_loading(qualified_assets, tmp_path, monkeypatch):
    binary = qualified_assets / "build/m8-llama-build/bin/llama-server.exe"
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"unqualified local binary")
    loaded = []
    monkeypatch.setattr(runtime_module.ModelArtifactVerifier, "verify", lambda *_: loaded.append(True))
    shared = LocalRuntimeFactory(qualified_assets)
    with pytest.raises(ControlError, match="local_model_binary_unqualified"):
        asyncio.run(shared.ready(tmp_path / "state"))
    assert not loaded and shared.server is None


def test_shared_runtime_starts_one_server_with_one_qualified_slot(qualified_assets, tmp_path, monkeypatch):
    binary = qualified_assets / "build/m8-llama-build/bin/llama-server.exe"
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"fake qualified local binary")
    monkeypatch.setattr(runtime_module, "QUALIFIED_LLAMA_HASH", hashlib.sha256(binary.read_bytes()).hexdigest())
    loaded, constructed, started, stopped = [], [], [], []
    event_loop_thread = threading.get_ident()

    def verify(_self, path):
        loaded.append((path, threading.get_ident()))
        return object()

    class FakeServer:
        def __init__(self, **arguments):
            constructed.append(arguments)

        def start(self, **arguments):
            started.append((arguments, threading.get_ident()))
            time.sleep(0.01)

        def stop(self):
            stopped.append(threading.get_ident())

    monkeypatch.setattr(runtime_module.ModelArtifactVerifier, "verify", verify)
    monkeypatch.setattr(runtime_module, "LlamaServerManager", FakeServer)
    shared = LocalRuntimeFactory(qualified_assets)

    async def scenario():
        await asyncio.gather(shared.ready(tmp_path / "state"), shared.ready(tmp_path / "state"))
        assert shared.server is not None
        await shared.close()

    asyncio.run(scenario())
    assert len(loaded) == len(constructed) == len(started) == len(stopped) == 1
    assert constructed[0]["profile"].slots == 1 and constructed[0]["profile"].context_per_slot == 4096
    assert loaded[0][1] != event_loop_thread and started[0][1] != event_loop_thread
    assert stopped[0] != event_loop_thread and shared.server is None


@pytest.mark.parametrize("stale", [False, True])
def test_run_check_dispatches_one_protected_check_and_rejects_stale_tree(project_state, fake_guest, stale):
    runtime = _runtime(project_state)
    mutable = runtime.state_root / "worker-inputs" / project_state.attempt.id.hex
    mutable.mkdir(parents=True)
    (mutable / "tracked.py").write_text("print('current worker source')\n", encoding="utf-8")
    with project_state.store.database.transaction() as tx:
        tx.execute("UPDATE attempts SET status='running',finished_at=NULL,session_id=? WHERE id=?",
                   (str(runtime.session_id), str(project_state.attempt.id)))
        tx.execute("UPDATE tasks SET status='active',integrated_sha=NULL,active_attempt_id=? WHERE id=?",
                   (str(project_state.attempt.id), str(project_state.task.id)))
    request = CheckDispatchRequest(
        operation_id=uuid4(), session_id=runtime.session_id, attempt_id=project_state.attempt.id,
        source_hash="f" * 64 if stale else scan_workspace(mutable).source_hash,
        manifest_hash=runtime.profile.manifest_hash, policy_hash=runtime.profile.policy_hash,
        check=runtime.profile.get_check("pytest"),
    )
    dispatcher = runtime_module._CheckDispatcher(runtime)
    fake_guest.status = SandboxCommandStatus.FAIL
    if stale:
        with pytest.raises(LocalForgeError):
            asyncio.run(dispatcher.dispatch(request))
        assert not fake_guest.requests
    else:
        result = asyncio.run(dispatcher.dispatch(request))
        assert result["command_id"] == "pytest" and result["status"] == "fail" and result["exit_code"] == 1
        assert len(fake_guest.requests) == 1 and len(fake_guest.requests[0].checks) == 1
        source = fake_guest.prepared[0].input_root / "source"
        assert (source / "tracked.py").read_text(encoding="utf-8") == "print('current worker source')\n"


@pytest.mark.parametrize("setting,configured,code", [
    ("worker", ResponsesEndpoint(), "local_provider_configuration_unsupported"),
    ("reviewer", ResponsesEndpoint(), "local_provider_configuration_unsupported"),
    ("runtime", RuntimeSettings(logical_workers=3), "runtime_slots_unqualified"),
    ("runtime", RuntimeSettings(logical_workers=2, inference_slots=2), "runtime_slots_unqualified"),
    ("context", ContextSettings(request_context_tokens=8192, worker_input_tokens=6000),
     "local_context_configuration_unqualified"),
])
def test_unqualified_runtime_configuration_fails_before_model_start(project_state, monkeypatch,
                                                                  setting, configured, code):
    project_state.control.settings = project_state.control.settings.model_copy(update={setting: configured})
    started = []
    monkeypatch.setattr(runtime_module, "LlamaServerManager", lambda **arguments: started.append(arguments))
    with pytest.raises(ControlError, match=code):
        _runtime(project_state)
    assert not started


@pytest.mark.parametrize("tokens", [[2, 3, 4], [True], [-1], "invalid"])
def test_local_token_counter_uses_private_template_and_tokenizer_only(qualified_assets, monkeypatch, tokens):
    shared = LocalRuntimeFactory(qualified_assets)
    shared.server = SimpleNamespace(token="PRIVATE_LOCAL_AUTH")
    calls = []

    class Response:
        def __init__(self, document):
            self.content = json.dumps(document).encode()

        def __enter__(self):
            return self

        def __exit__(self, *_arguments):
            return None

        def read(self, size):
            return self.content[:size]

    def fake_post(request, *, timeout):
        calls.append(request)
        assert timeout == 10
        if request.full_url.endswith("/apply-template"):
            return Response({"prompt": "PRIVATE_TEMPLATED_PROMPT"})
        assert request.full_url.endswith("/tokenize")
        return Response({"tokens": tokens})

    monkeypatch.setattr(runtime_module, "urlopen", fake_post)
    messages = (ModelMessage(role=MessageRole.SYSTEM, content="PRIVATE_SYSTEM"),
                ModelMessage(role=MessageRole.USER, content="PRIVATE_USER"))
    if tokens == [2, 3, 4]:
        assert asyncio.run(shared.count_input_tokens(messages)) == 3
    else:
        with pytest.raises(ControlError, match="tokenizer_response_invalid"):
            asyncio.run(shared.count_input_tokens(messages))
    assert len(calls) == 2 and all("127.0.0.1" in request.full_url for request in calls)
    assert all(request.headers["Authorization"] == "Bearer PRIVATE_LOCAL_AUTH" for request in calls)
    assert json.loads(calls[0].data)["messages"][0]["role"] == "system"
    assert json.loads(calls[1].data) == {
        "content": "PRIVATE_TEMPLATED_PROMPT", "add_special": True, "parse_special": True,
    }


@pytest.mark.parametrize("okay", [True, False])
def test_tool_wrapper_emits_bound_action_codes_without_tool_output(project_state, okay):
    runtime = _runtime(project_state)
    executor = runtime.conductor.tool_executor
    result = ToolResult(call_id=uuid4(), ok=okay, error_class=None if okay else "policy",
                        stdout="PRIVATE_TOOL_OUTPUT", value={"secret": "PRIVATE_RESULT"}, duration_ms=1)
    received = []

    class Delegate:
        async def execute(self, request, session):
            received.append((request, session))
            return result

    executor.delegate = Delegate()
    request, session = SimpleNamespace(name="read_file"), SimpleNamespace(attempt_id=project_state.attempt.id)
    assert asyncio.run(executor.execute(request, session)) == result
    assert received == [(request, session)]
    rows = project_state.store.database.fetch_all("SELECT * FROM events WHERE event_type='worker_action' ORDER BY sequence")
    payloads = [json.loads(row["payload_json"]) for row in rows]
    assert [payload["status"] for payload in payloads] == ["running", "completed"]
    assert payloads[-1]["tool_status"] == ("ok" if okay else "error")
    assert all(row["redacted"] == 1 and row["attempt_id"] == str(project_state.attempt.id) for row in rows)
    assert all("PRIVATE" not in row["payload_json"] for row in rows)


@pytest.mark.parametrize("marker,expected", [
    ("missing", "sandbox_state_unknown"), ("stopped", "sandbox_stopped"),
    ("mismatched", "sandbox_state_unknown"),
])
def test_sandbox_wrapper_reports_stopped_only_with_bound_durable_marker(project_state, fake_guest, marker, expected):
    runtime = _runtime(project_state)

    def record_ownership():
        prepared, request = fake_guest.prepared[-1], fake_guest.requests[-1]
        record = SandboxOwnershipRecord(
            run_id=request.run_id, session_id=request.session_id, attempt_id=request.attempt_id,
            request_hash="f" * 64 if marker == "mismatched" else request.request_hash,
            state="start_reserved", created_at=request.created_at,
        )
        write_sandbox_ownership(prepared.run_root, record)
        write_sandbox_ownership(prepared.run_root,
            record.model_copy(update={"state": "stopped", "stopped_at": request.created_at}), replace_started=True)

    if marker != "missing":
        fake_guest.on_run = record_ownership
    asyncio.run(asyncio.to_thread(runtime.trial_verify, _trial(project_state)))
    rows = project_state.store.database.fetch_all(
        "SELECT * FROM events WHERE event_type LIKE 'sandbox_%' ORDER BY sequence")
    assert [row["event_type"] for row in rows] == ["sandbox_requested", expected]
    assert all(row["redacted"] == 1 and row["attempt_id"] == str(project_state.attempt.id) for row in rows)
    report = ReportService(project_state.store, project_state.owner.state_root).status(project_state.project.id)
    assert report.sandbox.state == expected
