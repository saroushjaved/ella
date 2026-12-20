"""Conductor command receipts, project planning and asynchronous admission gates."""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import os
import subprocess
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from localforge.conductor.control import ControlError, ControlService
from localforge.conductor.ipc import ControlRequest
from localforge.conductor.owner_lock import StateRootOwner
from localforge.domain.project import ProjectStatus
from localforge.domain.task import TaskStatus
from localforge.errors import PersistenceError
from localforge.models.protocol import CancellationToken, PlanAction, PlanTaskDraft
from localforge.persistence.sqlite import SQLiteStore
from localforge.persistence.store import StateStore
from localforge.serialization import canonical_json_bytes


def _git(root, *arguments):
    environment = {key: value for key, value in os.environ.items()
                   if not key.upper().startswith("GIT_")}
    environment.update({
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0", "GIT_AUTHOR_NAME": "LocalForge Test",
        "GIT_AUTHOR_EMAIL": "localforge-test@localhost",
        "GIT_COMMITTER_NAME": "LocalForge Test",
        "GIT_COMMITTER_EMAIL": "localforge-test@localhost",
    })
    result = subprocess.run(["git", *arguments], cwd=root, capture_output=True,
                            text=True, check=True, timeout=30, env=environment)
    return result.stdout.strip()


@pytest.fixture
def control(tmp_path):
    repository = tmp_path / "repository"
    repository.mkdir()
    _git(repository, "init", "--quiet", "--initial-branch=main")
    (repository / "tracked.py").write_text("print('initial')\n", encoding="utf-8")
    _git(repository, "add", "--", "tracked.py")
    _git(repository, "commit", "--quiet", "-m", "initial")
    owner = StateRootOwner(tmp_path / "state").acquire()
    database = SQLiteStore(owner.state_root)
    store = StateStore(database)
    service = ControlService(store=store, owner=owner)
    yield service, store, owner, repository
    database.close()
    owner.release()


def _request(command, *, project=None, version=None, arguments=None, operation=None):
    return ControlRequest(operation_id=operation or uuid4(), command=command,
                          project_id=project, expected_version=version,
                          arguments=arguments or {})


def _plan(*, reverse=False, checks=("pytest",)):
    first = PlanTaskDraft(key="base", title="Base implementation",
                          description="Implement the base module", write_scope=("src/base.py",),
                          required_check_ids=checks, priority=3)
    second = PlanTaskDraft(key="dependent", title="Dependent implementation",
                           description="Implement the dependent module", dependency_keys=("base",),
                           write_scope=("src/dependent.py",), required_check_ids=checks, priority=2)
    return PlanAction(summary="A bounded two-task DAG",
                      tasks=(second, first) if reverse else (first, second))


async def _initialize(control):
    service, _, _, repository = control
    request = _request("init", arguments={"repository": str(repository),
        "objective": "Create a Python CLI token=PRIVATE_OBJECTIVE"})
    response = await service.handle(request)
    assert response.status == "completed", response
    assert response.project_id == request.operation_id
    assert response.project_version == 0
    return request, response


async def _freeze(control, *, proposal=None):
    service, _, _, _ = control
    _, initialized = await _initialize(control)
    response = await service.handle(_request("plan", project=initialized.project_id,
        version=initialized.project_version,
        arguments={"plan": (proposal or _plan()).model_dump(mode="json")}))
    assert response.status == "completed", response
    return response


def test_init_admits_clean_repository_and_persists_same_operation_once(control):
    service, store, _, repository = control

    async def scenario():
        request, response = await _initialize(control)
        project = store.get_project(response.project_id)
        assert project.status is ProjectStatus.DRAFT
        assert not project.supervisor_policy.enabled
        assert project.initial_sha == _git(repository, "rev-parse", "HEAD")
        assert _git(repository, "rev-parse", project.integration_ref) == project.integration_tip
        assert await service.handle(request) == response
        assert store.database.fetch_one("SELECT COUNT(*) FROM projects")[0] == 1
        assert store.database.fetch_one("SELECT COUNT(*) FROM control_operations")[0] == 1
        changed = request.model_copy(update={"arguments": {
            **request.arguments, "objective": "Different request with same operation identity"}})
        rejected = await service.handle(changed)
        assert rejected.error_type == "operation_conflict"
        assert store.get_project(project.id) == project

    asyncio.run(scenario())


def test_desktop_draft_review_never_executes_or_accepts_mutation_flags(control):
    from localforge.integration.draft_import import run

    service, store, owner, repository = control
    uid = str(uuid4())
    payload = {"reviewId": uid, "stateRoot": str(owner.state_root),
               "objective": "Private fixture", "repository": str(repository)}
    decision = {"reviewId": uid, "confirmed": True}
    calls = []

    def send(endpoint, message, *, timeout_seconds):
        assert endpoint == owner.pipe_endpoint
        assert timeout_seconds == 30
        calls.append(message.command)
        return asyncio.run(service.handle(message))

    def submit(*frames):
        source = io.BytesIO(b"".join(json.dumps(frame).encode() + b"\n" for frame in frames))
        sink = io.BytesIO()
        code = run(source, sink, send)
        assert b"Private fixture" not in sink.getvalue()
        return code, [json.loads(line) for line in sink.getvalue().splitlines()]

    for override in ({"enable_supervisor": True}, {"create_repo": True}, {"command": "build"},
                     {"repository": "relative"}, {"repository": str(owner.state_root)},
                     {"repository": str(repository / ".." / "repository")}, {"objective": "\u202ehello"}):
        assert submit(payload | override, decision)[0] == 1
    assert calls == []
    for reply in (None, {"confirmed": True}, decision | {"reviewId": str(uuid4())},
                  decision | {"confirmed": 1}, decision | {"plan": {}}):
        frames = [payload] if reply is None else [payload, reply]
        assert submit(*frames)[0] == 1
        assert calls.pop() == "projects" and not calls
    assert store.database.fetch_one("SELECT count(*) FROM control_operations")[0] == 0
    assert _git(repository, "for-each-ref", "refs/localforge") == ""
    code, results = submit(payload, decision)
    assert (code, calls) == (0, ["projects", "init", "status", "inspect"])
    assert results == [{"state": "ready", "reviewId": uid, "head": _git(repository, "rev-parse", "HEAD")},
                       {"state": "saved", "reviewId": uid}]
    project = store.get_project(UUID(uid))
    assert project.objective == payload["objective"]
    assert project.status is ProjectStatus.DRAFT and not project.supervisor_policy.enabled
    assert store.database.fetch_one("SELECT count(*) FROM tasks")[0] == 0


def test_reviewed_admission_rejects_head_changes_and_extra_flags(control):
    service, store, _, repository = control
    args = {"repository": str(repository), "objective": "Private fixture",
            "reviewed_head": _git(repository, "rev-parse", "HEAD")}
    for override in ({"enable_supervisor": True}, {"create_repo": True},
                     {"plan": {}}, {"reviewed_head": None}):
        response = asyncio.run(service.handle(_request("init", arguments=args | override)))
        assert response.error_type == "invalid_arguments"
    _git(repository, "commit", "--allow-empty", "-m", "changed")
    rejected = asyncio.run(service.handle(_request("init", arguments=args)))
    assert rejected.status == "failed"
    assert store.database.fetch_one("SELECT count(*) FROM projects")[0] == 0
    assert _git(repository, "for-each-ref", "refs/localforge") == ""


def test_project_catalog_is_bounded_and_exposes_only_safe_summary(control):
    service, _, _, _ = control

    async def scenario():
        _, initialized = await _initialize(control)
        response = await service.handle(_request("projects"))
        assert response.status == "completed"
        assert response.project_id is None
        assert response.result["has_more"] is False
        assert response.result["projects"] == [{
            "id": str(initialized.project_id),
            "status": "draft",
            "version": 0,
            "profile": "python_cli",
            "updated_at": response.result["projects"][0]["updated_at"],
        }]
        assert set(response.result["projects"][0]) == {"id", "status", "version", "profile", "updated_at"}
        denied = await service.handle(_request("projects", project=initialized.project_id))
        assert denied.status == "failed" and denied.error_type == "invalid_arguments"

    asyncio.run(scenario())


@pytest.mark.parametrize("reverse", [False, True], ids=["ordered_dag", "reversed_dag"])
def test_plan_freezes_full_dag_and_canonical_ids_atomically(control, reverse):
    service, store, _, _ = control

    async def scenario():
        response = await _freeze(control, proposal=_plan(reverse=reverse))
        project = store.get_project(response.project_id)
        assert project.status is ProjectStatus.READY
        assert project.plan_version == 2 and project.version == 1
        rows = store.database.fetch_all("SELECT id FROM tasks WHERE project_id=?", (str(project.id),))
        tasks = [store.get_task(UUID(row["id"])) for row in rows]
        base = next(task for task in tasks if task.description == "Implement the base module")
        dependent = next(task for task in tasks if task.id != base.id)
        assert dependent.dependency_ids == (base.id,)
        assert store.get_task_dependencies(dependent.id)[0].prerequisite_task_id == base.id
        plan = store.get_project_plan(project.id)
        assert set(plan["canonical_task_ids"]) == {str(task.id) for task in tasks}
        again = await service.handle(_request("plan", project=project.id, version=project.version,
            arguments={"plan": _plan().model_dump(mode="json")}))
        assert again.error_type == "plan_already_frozen"
        assert store.get_project_plan(project.id) == plan

    asyncio.run(scenario())


def test_plan_partial_insert_failure_rolls_back_project_and_tasks(control, monkeypatch):
    service, store, _, _ = control

    async def scenario():
        _, initialized = await _initialize(control)
        original = store.create_task
        calls = 0

        def fail_second(*arguments, **keywords):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise PersistenceError("injected task persistence failure PRIVATE_DETAIL")
            return original(*arguments, **keywords)

        monkeypatch.setattr(store, "create_task", fail_second)
        response = await service.handle(_request("plan", project=initialized.project_id,
            version=0, arguments={"plan": _plan().model_dump(mode="json")}))
        assert response.status == "failed"
        assert b"PRIVATE" not in canonical_json_bytes(response)
        project = store.get_project(initialized.project_id)
        assert project.status is ProjectStatus.DRAFT and project.version == 0
        assert store.get_project_plan(project.id) == {}
        assert store.database.fetch_one("SELECT COUNT(*) FROM tasks")[0] == 0

    asyncio.run(scenario())


@pytest.mark.parametrize("version", [None, 2])
def test_mutations_require_exact_current_project_version(control, version):
    service, store, _, _ = control

    async def scenario():
        _, initialized = await _initialize(control)
        response = await service.handle(_request("plan", project=initialized.project_id,
            version=version, arguments={"plan": _plan().model_dump(mode="json")}))
        assert response.status == "failed" and response.error_type == "stale_project_version"
        assert store.get_project(initialized.project_id).version == 0
        assert store.database.fetch_one("SELECT COUNT(*) FROM tasks")[0] == 0

    asyncio.run(scenario())


def test_untrusted_check_refused_before_plan_or_task_mutation(control):
    service, store, _, _ = control

    async def scenario():
        _, initialized = await _initialize(control)
        response = await service.handle(_request("plan", project=initialized.project_id,
            version=0, arguments={"plan": _plan(checks=("execute_shell",)).model_dump(mode="json")}))
        assert response.status == "failed"
        assert store.get_project(initialized.project_id).status is ProjectStatus.DRAFT
        assert store.get_project_plan(initialized.project_id) == {}
        assert store.database.fetch_one("SELECT COUNT(*) FROM tasks")[0] == 0

    asyncio.run(scenario())


def test_receipts_survive_new_control_session_without_reexecuting(control):
    service, store, owner, _ = control

    async def scenario():
        request, response = await _initialize(control)
        replacement = ControlService(store=store, owner=owner)
        assert replacement.session_id != service.session_id
        assert await replacement.handle(request) == response
        assert store.database.fetch_one("SELECT COUNT(*) FROM projects")[0] == 1

    asyncio.run(scenario())


@pytest.mark.parametrize("accepted", [False, True], ids=["pending", "accepted"])
def test_old_session_unfinished_operation_is_fenced_without_replay(control, accepted):
    service, store, owner, repository = control
    request = _request("init", arguments={"repository": str(repository), "objective": "original"})
    now = datetime.now(UTC).isoformat()
    response = None
    if accepted:
        from localforge.conductor.ipc import ControlResponse
        response = ControlResponse(operation_id=request.operation_id, status="accepted").model_dump_json()
    with store.database.transaction() as tx:
        tx.execute("""INSERT INTO control_operations
            (id,request_hash,command,project_id,session_id,status,response_json,created_at,updated_at)
            VALUES (?,?,?,?,?,?,?,?,?)""", (str(request.operation_id),
            hashlib.sha256(canonical_json_bytes(request)).hexdigest(), "init", None,
            str(service.session_id), "accepted" if accepted else "pending", response, now, now))
    replacement = ControlService(store=store, owner=owner)
    outcome = asyncio.run(replacement.handle(request))
    assert outcome.status == "failed" and outcome.error_type == "operation_interrupted"
    assert store.database.fetch_one("SELECT COUNT(*) FROM projects")[0] == 0
    assert not (owner.state_root / "projects" / request.operation_id.hex).exists()


class _Runtime:
    def __init__(self, service, *, recovery_error=None, ready_error=None, final_pass=True):
        self.service = service
        self.calls = []
        self.recovery_error = recovery_error
        self.ready_error = ready_error
        self.final_pass = final_pass
        self.conductor = _Conductor(service, self.calls)

    async def recover(self, project):
        self.calls.append("recover")
        if self.recovery_error:
            raise self.recovery_error

    async def ready(self):
        self.calls.append("ready")
        if self.ready_error:
            raise self.ready_error

    async def plan(self, project):
        self.calls.append("plan")
        return _plan()

    async def final_verify(self, project):
        self.calls.append("final_verify")
        assert project.status is ProjectStatus.VERIFYING
        return self.final_pass


class _Conductor:
    logical_workers = 2

    def __init__(self, service, calls):
        self.service, self.calls = service, calls
        self._cancel = CancellationToken()

    def prepare(self, task):
        self.calls.append("prepare")
        return task

    async def run_one(self, project_id, task):
        self.calls.append("run_one")
        latest = self.service.store.get_task(task.id)
        with self.service.store.database.transaction() as tx:
            tx.execute("UPDATE tasks SET status='integrated',integrated_sha=?,version=version+1 WHERE id=?",
                       (latest.base_sha, str(task.id)))

    def pause(self, project_id, *, expected_project_version=None):
        self.calls.append("pause")
        project = self.service.store.get_project(project_id)
        if expected_project_version is not None:
            assert project.version == expected_project_version
        self.service._transition(project, ProjectStatus.PAUSING)

    def finish_pause(self, project_id):
        self.calls.append("finish_pause")
        self.service._transition(self.service.store.get_project(project_id), ProjectStatus.PAUSED)

    def cancel(self, project_id, *, expected_project_version=None):
        self.calls.append("cancel")
        project = self.service.store.get_project(project_id)
        if expected_project_version is not None:
            assert project.version == expected_project_version
        self.service._transition(project, ProjectStatus.CANCELLED)
        self._cancel.cancel()


@pytest.mark.parametrize("command", ["run", "resume"])
def test_recovery_fence_precedes_ready_and_scheduling(control, command):
    service, store, _, _ = control

    async def scenario():
        frozen = await _freeze(control)
        runtime = _Runtime(service, recovery_error=ControlError("repository_diverged"))
        service.runtime_factory = lambda project, owner: runtime
        request = _request(command, project=frozen.project_id, version=1)
        assert (await service.handle(request)).status == "accepted"
        await service._jobs[frozen.project_id]
        response = await service.handle(request)
        assert response.status == "failed" and response.error_type == "repository_diverged"
        assert runtime.calls == ["recover"]
        assert service._jobs[frozen.project_id].done()
        assert store.get_project(frozen.project_id).status is ProjectStatus.READY
        assert store.database.fetch_one("SELECT COUNT(*) FROM attempts")[0] == 0

    asyncio.run(scenario())


@pytest.mark.parametrize("final_pass", [True, False], ids=["passes", "fails"])
def test_accepted_job_finishes_durable_receipt_after_final_verification(control, final_pass):
    service, store, _, _ = control

    async def scenario():
        frozen = await _freeze(control)
        runtime = _Runtime(service, final_pass=final_pass)
        service.runtime_factory = lambda project, owner: runtime
        request = _request("run", project=frozen.project_id, version=1)
        accepted = await service.handle(request)
        assert accepted.status == "accepted"
        await service._jobs[frozen.project_id]
        final = await service.handle(request)
        assert final.status == "completed"
        project = store.get_project(frozen.project_id)
        assert project.status is (ProjectStatus.SUCCEEDED if final_pass else ProjectStatus.FAILED)
        assert runtime.calls == ["recover", "ready", "prepare", "run_one", "prepare", "run_one", "final_verify"]
        assert store.database.fetch_one("SELECT status FROM control_operations WHERE id=?",
                                       (str(request.operation_id),))[0] == "completed"
        assert list((service.root / "reports").rglob("*.json"))

    asyncio.run(scenario())


def test_async_runtime_failure_has_safe_terminal_receipt_and_no_execution(control):
    service, store, _, _ = control

    async def scenario():
        frozen = await _freeze(control)
        runtime = _Runtime(service, ready_error=RuntimeError("credential=PRIVATE_RUNTIME"))
        service.runtime_factory = lambda project, owner: runtime
        request = _request("run", project=frozen.project_id, version=1)
        assert (await service.handle(request)).status == "accepted"
        await service._jobs[frozen.project_id]
        failed = await service.handle(request)
        assert failed.status == "failed" and failed.error_type == "execution_failed"
        assert b"PRIVATE" not in canonical_json_bytes(failed)
        assert runtime.calls == ["recover", "ready"]
        assert store.get_project(frozen.project_id).status is ProjectStatus.READY
        assert store.database.fetch_one("SELECT COUNT(*) FROM attempts")[0] == 0
        inspection = await service.handle(_request("inspect", project=frozen.project_id,
            arguments={"operation_id": str(request.operation_id)}))
        assert inspection.result["status"] == "failed"
        assert inspection.result["response"]["error_type"] == "execution_failed"

    asyncio.run(scenario())


def test_prepare_failure_pauses_project_and_retains_partial_artifact(control):
    service, store, _, _ = control

    async def scenario():
        frozen = await _freeze(control)
        runtime = _Runtime(service)
        artifact = service.root / "partial-preparation.txt"

        def fail_prepare(task):
            runtime.calls.append("prepare")
            artifact.write_text("retained for recovery", encoding="utf-8")
            raise RuntimeError("credential=PRIVATE_PREPARATION")

        runtime.conductor.prepare = fail_prepare
        service.runtime_factory = lambda project, owner: runtime
        request = _request("run", project=frozen.project_id, version=1)
        assert (await service.handle(request)).status == "accepted"
        await service._jobs[frozen.project_id]

        project = store.get_project(frozen.project_id)
        failed = await service.handle(request)
        assert project.status is ProjectStatus.PAUSED
        assert failed.status == "failed" and failed.error_type == "execution_failed"
        assert failed.project_version == project.version
        assert b"PRIVATE" not in canonical_json_bytes(failed)
        assert runtime.calls == ["recover", "ready", "prepare"]
        assert store.database.fetch_one("SELECT COUNT(*) FROM attempts")[0] == 0
        assert artifact.read_text(encoding="utf-8") == "retained for recovery"
        event = store.database.fetch_one(
            "SELECT event_type,entity_version FROM events ORDER BY sequence DESC LIMIT 1")
        assert tuple(event) == ("operation_failed", project.version)
        await service.close()
        assert store.get_project(frozen.project_id).status is ProjectStatus.PAUSED

    asyncio.run(scenario())


@pytest.mark.parametrize("bad_code", [123, "PRIVATE_SECRET\ninvalid", "ValueError"])
def test_arbitrary_exception_codes_cannot_break_terminal_operation_receipt(control, bad_code):
    service, _, _, _ = control

    async def scenario():
        frozen = await _freeze(control)
        error = RuntimeError("PRIVATE_RUNTIME")
        error.code = bad_code
        runtime = _Runtime(service, ready_error=error)
        service.runtime_factory = lambda project, owner: runtime
        request = _request("run", project=frozen.project_id, version=1)
        assert (await service.handle(request)).status == "accepted"
        await service._jobs[frozen.project_id]
        response = await service.handle(request)
        assert response.status == "failed" and response.error_type == "execution_failed"
        assert b"PRIVATE" not in canonical_json_bytes(response)

    asyncio.run(scenario())


def test_explicit_build_finishes_without_planner_calls(control):
    service, store, _, repository = control

    async def scenario():
        runtime = _Runtime(service)
        service.runtime_factory = lambda project, owner: runtime
        request = _request("build", arguments={"repository": str(repository),
            "objective": "Implement a small CLI", "plan": _plan().model_dump(mode="json")})
        accepted = await service.handle(request)
        assert accepted.status == "accepted"
        await service._jobs[accepted.project_id]
        completed = await service.handle(request)
        assert completed.status == "completed"
        assert store.get_project(accepted.project_id).status is ProjectStatus.SUCCEEDED
        assert "plan" not in runtime.calls and runtime.calls[:2] == ["recover", "ready"]

    asyncio.run(scenario())


def test_cancel_during_recovery_prevents_model_readiness(control):
    service, store, _, _ = control

    async def scenario():
        frozen = await _freeze(control)
        entered, release = asyncio.Event(), asyncio.Event()
        runtime = _Runtime(service)

        async def wait_recover(project):
            runtime.calls.append("recover")
            entered.set()
            await release.wait()

        runtime.recover = wait_recover
        service.runtime_factory = lambda project, owner: runtime
        request = _request("run", project=frozen.project_id, version=1)
        assert (await service.handle(request)).status == "accepted"
        await entered.wait()
        cancel_request = _request("cancel", project=frozen.project_id, version=1)
        cancelled = await service.handle(cancel_request)
        assert cancelled.status == "accepted"
        release.set()
        await service._jobs[frozen.project_id]
        await asyncio.gather(*tuple(service._control_jobs))
        assert (await service.handle(cancel_request)).status == "completed"
        assert store.get_project(frozen.project_id).status is ProjectStatus.CANCELLED
        assert runtime.calls == ["recover", "cancel"]

    asyncio.run(scenario())


def test_cancel_during_runtime_startup_never_schedules_work(control):
    service, store, _, _ = control

    async def scenario():
        frozen = await _freeze(control)
        entered, release = asyncio.Event(), asyncio.Event()
        runtime = _Runtime(service)

        async def wait_ready():
            runtime.calls.append("ready")
            entered.set()
            await release.wait()

        runtime.ready = wait_ready
        service.runtime_factory = lambda project, owner: runtime
        request = _request("run", project=frozen.project_id, version=1)
        assert (await service.handle(request)).status == "accepted"
        await entered.wait()
        cancel_request = _request("cancel", project=frozen.project_id,
            version=store.get_project(frozen.project_id).version)
        cancelled = await service.handle(cancel_request)
        assert cancelled.status == "accepted"
        release.set()
        await service._jobs[frozen.project_id]
        await asyncio.gather(*tuple(service._control_jobs))
        assert (await service.handle(cancel_request)).status == "completed"
        assert store.get_project(frozen.project_id).status is ProjectStatus.CANCELLED
        assert all(store.get_task(UUID(row["id"])).status is TaskStatus.CANCELLED
                   for row in store.database.fetch_all("SELECT id FROM tasks"))
        assert "prepare" not in runtime.calls and "run_one" not in runtime.calls

    asyncio.run(scenario())


def test_busy_owner_refuses_duplicate_or_second_project_jobs(control):
    service, _, _, _ = control

    async def scenario():
        first = await _freeze(control)
        second = await _freeze(control)
        entered, release = asyncio.Event(), asyncio.Event()
        runtime = _Runtime(service)

        async def wait_ready():
            runtime.calls.append("ready")
            entered.set()
            await release.wait()

        runtime.ready = wait_ready
        service.runtime_factory = lambda project, owner: runtime
        assert (await service.handle(_request("run", project=first.project_id, version=1))).status == "accepted"
        await entered.wait()
        duplicate = await service.handle(_request("resume", project=first.project_id, version=1))
        other = await service.handle(_request("run", project=second.project_id, version=1))
        assert duplicate.error_type == "project_busy"
        assert other.error_type == "conductor_busy"
        assert set(service._jobs) == {first.project_id}
        release.set()
        await service._jobs[first.project_id]

    asyncio.run(scenario())


def test_pause_active_job_finishes_paused_before_receipt(control):
    service, store, _, _ = control

    async def scenario():
        frozen = await _freeze(control)
        entered, release = asyncio.Event(), asyncio.Event()
        runtime = _Runtime(service)

        async def wait_attempt(project_id, task):
            runtime.calls.append("run_one")
            entered.set()
            await release.wait()

        runtime.conductor.run_one = wait_attempt
        service.runtime_factory = lambda project, owner: runtime
        request = _request("run", project=frozen.project_id, version=1)
        assert (await service.handle(request)).status == "accepted"
        await entered.wait()
        pause_request = _request("pause", project=frozen.project_id,
            version=store.get_project(frozen.project_id).version)
        paused = await service.handle(pause_request)
        assert paused.status == "accepted"
        assert store.get_project(frozen.project_id).status is ProjectStatus.PAUSING
        release.set()
        await service._jobs[frozen.project_id]
        await asyncio.gather(*tuple(service._control_jobs))
        assert (await service.handle(pause_request)).status == "completed"
        assert store.get_project(frozen.project_id).status is ProjectStatus.PAUSED
        assert runtime.calls[-1] == "finish_pause"
        assert (await service.handle(request)).status == "completed"

    asyncio.run(scenario())


def test_late_planner_cannot_overwrite_newer_project_version(control):
    service, store, _, _ = control

    async def scenario():
        _, initialized = await _initialize(control)
        entered, release = asyncio.Event(), asyncio.Event()
        runtime = _Runtime(service)

        async def delayed_plan(project):
            entered.set()
            await release.wait()
            return _plan()

        runtime.plan = delayed_plan
        service.runtime_factory = lambda project, owner: runtime
        request = _request("plan", project=initialized.project_id, version=0)
        assert (await service.handle(request)).status == "accepted"
        await entered.wait()
        project = store.get_project(initialized.project_id)
        store.save_project(project.model_copy(update={"version": 1}), expected_version=0)
        release.set()
        await service._jobs[initialized.project_id]
        failed = await service.handle(request)
        assert failed.error_type == "stale_project_version"
        assert store.get_project_plan(initialized.project_id) == {}
        assert store.database.fetch_one("SELECT COUNT(*) FROM tasks")[0] == 0

    asyncio.run(scenario())


def test_cancel_planning_drains_late_proposal_and_keeps_project_draft(control):
    service, store, _, _ = control

    async def scenario():
        _, initialized = await _initialize(control)
        entered, release = asyncio.Event(), asyncio.Event()
        runtime = _Runtime(service)

        async def delayed_plan(project):
            entered.set()
            await release.wait()
            return _plan()

        runtime.plan = delayed_plan
        service.runtime_factory = lambda project, owner: runtime
        plan_request = _request("plan", project=initialized.project_id, version=0)
        assert (await service.handle(plan_request)).status == "accepted"
        await entered.wait()
        cancel_request = _request("cancel", project=initialized.project_id, version=0)
        accepted = await service.handle(cancel_request)
        assert accepted.status == "accepted" and accepted.project_version == 1
        assert accepted.result["planning_operation_cancelled"]
        assert runtime.conductor._cancel.cancelled
        assert (await service.handle(cancel_request)).status == "accepted"
        release.set()
        await service._jobs[initialized.project_id]
        await asyncio.gather(*tuple(service._control_jobs))
        assert (await service.handle(cancel_request)).status == "completed"
        assert (await service.handle(plan_request)).error_type == "operation_cancelled"
        project = store.get_project(initialized.project_id)
        assert project.status is ProjectStatus.DRAFT and project.version == 1
        assert store.get_project_plan(project.id) == {}
        assert store.database.fetch_one("SELECT COUNT(*) FROM tasks")[0] == 0
        frozen = await service.handle(_request("plan", project=project.id, version=1,
            arguments={"plan": _plan().model_dump(mode="json")}))
        assert frozen.status == "completed" and frozen.project_version == 2

    asyncio.run(scenario())


def test_cancel_receipt_stays_accepted_until_previous_publication_drains(control):
    service, store, _, _ = control

    async def scenario():
        frozen = await _freeze(control)
        entered, release = asyncio.Event(), asyncio.Event()
        runtime = _Runtime(service)
        publications = []

        async def delayed_publication(project_id, task):
            entered.set()
            await release.wait()
            publications.append(task.id)

        runtime.conductor.run_one = delayed_publication
        service.runtime_factory = lambda project, owner: runtime
        run_request = _request("run", project=frozen.project_id, version=1)
        assert (await service.handle(run_request)).status == "accepted"
        await entered.wait()
        project = store.get_project(frozen.project_id)
        cancel_request = _request("cancel", project=project.id, version=project.version)
        assert (await service.handle(cancel_request)).status == "accepted"
        assert publications == []
        assert (await service.handle(cancel_request)).status == "accepted"
        release.set()
        await service._jobs[project.id]
        await asyncio.gather(*tuple(service._control_jobs))
        assert (await service.handle(cancel_request)).status == "completed"
        completed_publications = tuple(publications)
        await asyncio.sleep(0)
        assert tuple(publications) == completed_publications
        assert store.get_project(project.id).status is ProjectStatus.CANCELLED

    asyncio.run(scenario())


@pytest.mark.parametrize('action', ['cancel_run', 'cancel_plan', 'shutdown'])
def test_queued_stop_settles_receipt_without_loading_runtime(control, action):
    service, store, _, _ = control

    async def scenario():
        if action == 'cancel_plan':
            _, project = await _initialize(control)
            command = 'plan'
        else:
            project = await _freeze(control)
            command = 'run'
        calls = []

        def forbidden_runtime(*args):
            calls.append(args)
            raise AssertionError('Stopped queued work must not load a runtime')

        service.runtime_factory = forbidden_runtime
        request = _request(command, project=project.project_id,
                           version=project.project_version)
        assert (await service.handle(request)).status == 'accepted'
        if action == 'shutdown':
            await service.close()
        else:
            cancel = _request('cancel', project=project.project_id,
                              version=project.project_version)
            assert (await service.handle(cancel)).status == 'accepted'
            await service._jobs[project.project_id]
            await asyncio.gather(*tuple(service._control_jobs))
            assert (await service.handle(cancel)).status == 'completed'
        assert calls == []
        receipt = await service.handle(_request('inspect', project=project.project_id,
            arguments={'operation_id': str(request.operation_id)}))
        assert receipt.result['status'] == 'failed'
        expected = 'conductor_stopping' if action == 'shutdown' else 'operation_cancelled'
        assert receipt.result['response']['error_type'] == expected
        if action == 'cancel_plan':
            assert store.get_project(project.project_id).status is ProjectStatus.DRAFT
            assert store.get_project_plan(project.project_id) == {}

    asyncio.run(scenario())


def test_report_failures_and_operation_inspection_redact_private_state(control):
    service, store, _, _ = control

    async def scenario():
        request, initialized = await _initialize(control)
        for command, arguments in [("status", {}), ("inspect", {}), ("failures", {}),
                                   ("report", {}), ("inspect", {"operation_id": str(request.operation_id)})]:
            response = await service.handle(_request(command, project=initialized.project_id,
                                                       arguments=arguments))
            assert response.status == "completed"
            assert b"PRIVATE" not in canonical_json_bytes(response)
        assert store.database.fetch_one("SELECT COUNT(*) FROM control_operations")[0] == 1
        response = await service.handle(_request("inspect", project=initialized.project_id,
                                                 arguments={"operation_id": str(uuid4())}))
        assert response.error_type == "operation_not_found"
        response = await service.handle(_request("status", project=initialized.project_id,
                                                 arguments={"dump_raw_logs": True}))
        assert response.error_type == "invalid_arguments"

    asyncio.run(scenario())


def test_lost_state_owner_refuses_command_without_mutation(control):
    service, store, owner, _ = control
    owner.release()
    response = asyncio.run(service.handle(_request("init", arguments={
        "repository": str(control[3]), "objective": "new project"})))
    assert response.status == "failed" and response.error_type == "owner_required"
    assert store.database.fetch_one("SELECT COUNT(*) FROM projects")[0] == 0
