"""CLI sends typed requests to its owner and preserves ambiguous operation IDs."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from uuid import UUID, uuid1, uuid4

import pytest

from localforge.__main__ import main
from localforge.conductor.ipc import (
    ControlResponse,
    IPCConnectionTimeoutError,
    IPCTimeoutError,
)
from localforge.conductor.owner_lock import StateRootOwner
from localforge.models.protocol import PlanAction, PlanTaskDraft


def _reply(message, *, status="completed", version=7, error=None, result=None):
    return ControlResponse(operation_id=message.operation_id, project_id=message.project_id,
                           project_version=version, status=status, error_type=error,
                           result=result or {})


def test_new_run_fetches_current_version_then_sends_typed_operation(tmp_path, monkeypatch, capsys):
    project = uuid4()
    sent = []

    def send(endpoint, message, timeout_seconds=10):
        sent.append(message)
        return _reply(message, status="accepted" if message.command == "run" else "completed")

    def no_owner_acquire(*args, **kwargs):
        pytest.fail("CLI must not acquire the conductor's writer lock")

    monkeypatch.setattr("localforge.cli.commands.request", send)
    monkeypatch.setattr(StateRootOwner, "acquire", no_owner_acquire)
    assert main(["run", str(project), "--state-root", str(tmp_path / "state"),
                 "--no-start", "--json"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["status"] == "accepted"
    assert [message.command for message in sent] == ["status", "run"]
    assert sent[1].expected_version == 7
    assert sent[1].operation_id.version == 4
    assert sent[0].operation_id != sent[1].operation_id
    assert sent[1].arguments == {}


def test_retry_requires_original_version_and_transmits_identical_identity(tmp_path, monkeypatch, capsys):
    project, operation = uuid4(), uuid4()
    sent = []
    monkeypatch.setattr("localforge.cli.commands.request", lambda endpoint, message:
        sent.append(message) or _reply(message))
    with pytest.raises(SystemExit) as stopped:
        main(["resume", str(project), "--operation-id", str(operation), "--no-start"])
    assert stopped.value.code == 2
    assert not sent
    assert "original --expected-version" in capsys.readouterr().err
    assert main(["resume", str(project), "--operation-id", str(operation),
        "--expected-version", "4", "--state-root", str(tmp_path / "state"),
        "--no-start", "--json"]) == 0
    assert len(sent) == 1
    assert sent[0].operation_id == operation and sent[0].expected_version == 4


def test_plan_file_is_validated_and_sent_as_data(tmp_path, monkeypatch, capsys):
    project = uuid4()
    plan = PlanAction(summary="Reviewed plan", tasks=(PlanTaskDraft(
        key="cli", title="CLI", description="Implement the CLI", write_scope=("src",),
        required_check_ids=("pytest",)),))
    path = tmp_path / "plan.json"
    path.write_text(plan.model_dump_json(), encoding="utf-8")
    sent = []
    monkeypatch.setattr("localforge.cli.commands.request", lambda endpoint, message:
        sent.append(message) or _reply(message))
    assert main(["plan", str(project), "--plan-file", str(path), "--expected-version", "0",
        "--state-root", str(tmp_path / "state"), "--no-start", "--json"]) == 0
    assert sent[0].arguments == {"plan": plan.model_dump(mode="json")}
    path.write_bytes(b" " * (128 * 1024 + 1))
    with pytest.raises(SystemExit):
        main(["plan", str(project), "--plan-file", str(path), "--expected-version", "0",
              "--no-start"])
    assert len(sent) == 1
    assert "exceeds 128 KiB" in capsys.readouterr().err


def test_failed_response_is_exit_one_with_safe_error_code(monkeypatch, capsys):
    monkeypatch.setattr("localforge.cli.commands.request", lambda endpoint, message:
        _reply(message, status="failed", error="repository_diverged"))
    assert main(["status", str(uuid4()), "--no-start", "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["error_type"] == "repository_diverged"


def test_post_connection_timeout_reports_unknown_without_autostart_or_replay(monkeypatch, capsys):
    project, operation = uuid4(), uuid4()
    sent = []

    def send(endpoint, message, timeout_seconds=10):
        sent.append(message)
        raise IPCTimeoutError("named pipe I/O deadline expired")

    monkeypatch.setattr("localforge.cli.commands.request", send)
    monkeypatch.setattr("localforge.cli.commands._launch", lambda *args:
        pytest.fail("Ambiguous transmitted operations must not trigger automatic launch/replay"))
    assert main(["resume", str(project), "--operation-id", str(operation),
                 "--expected-version", "5", "--json"]) == 2
    output = json.loads(capsys.readouterr().out)
    assert output["status"] == "unknown"
    assert output["operation_id"] == str(operation) and output["expected_version"] == 5
    assert len(sent) == 1


def test_absent_owner_launch_and_connection_poll_keep_original_request(tmp_path, monkeypatch, capsys):
    sent, launched = [], []

    def send(endpoint, message, timeout_seconds=10):
        sent.append(message)
        if len(sent) < 3:
            raise IPCConnectionTimeoutError("named pipe connection deadline expired")
        return _reply(message)

    monkeypatch.setattr("localforge.cli.commands.request", send)
    monkeypatch.setattr("localforge.cli.commands._launch", lambda root, args: launched.append(root))
    monkeypatch.setattr("localforge.cli.commands.time.sleep", lambda duration: None)
    assert main(["status", str(uuid4()), "--state-root", str(tmp_path / "state"), "--json"]) == 0
    assert len(launched) == 1 and len(sent) == 3
    assert all(message == sent[0] for message in sent)
    assert json.loads(capsys.readouterr().out)["status"] == "completed"


def test_uuid1_operation_and_project_are_rejected_before_transport(monkeypatch):
    monkeypatch.setattr("localforge.cli.commands.request", lambda *args:
        pytest.fail("Invalid identities must not reach IPC"))
    with pytest.raises(SystemExit):
        main(["status", str(uuid1()), "--no-start"])
    with pytest.raises(SystemExit):
        main(["status", str(uuid4()), "--operation-id", str(uuid1()), "--no-start"])


@pytest.mark.skipif(os.name != "nt", reason="native Windows separate-process CLI gate")
def test_separate_process_owner_init_plan_status_and_durable_report(tmp_path, capsys):
    from tests.m10.test_control import _git, _plan

    repository = tmp_path / "repo"
    repository.mkdir()
    _git(repository, "init", "--quiet", "--initial-branch=main")
    (repository / "tracked.py").write_text("print('initial')\n", encoding="utf-8")
    _git(repository, "add", "--", "tracked.py")
    _git(repository, "commit", "--quiet", "-m", "initial")
    initial = _git(repository, "rev-parse", "HEAD")
    state = tmp_path / "state"
    plan_file = tmp_path / "plan.json"
    plan_file.write_text(_plan(reverse=True).model_dump_json(), encoding="utf-8")
    assets = Path(__file__).resolve().parents[2]
    environment = dict(os.environ)
    environment["PYTHONPATH"] = str(assets / "src")
    with (tmp_path / "conductor.log").open("wb") as log:
        process = subprocess.Popen([sys.executable, "-m", "localforge.conductor.server",
            "--state-root", str(state), "--assets-root", str(assets), "--idle-seconds", "2"],
            cwd=assets, env=environment, stdin=subprocess.DEVNULL, stdout=log,
            stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            assert main(["init", str(repository), "--objective", "A deterministic CLI gate",
                "--state-root", str(state), "--no-start", "--json"]) == 0
            initialized = json.loads(capsys.readouterr().out)
            project = initialized["project_id"]
            assert UUID(project).version == 4
            assert main(["plan", project, "--plan-file", str(plan_file),
                "--expected-version", "0", "--state-root", str(state), "--no-start", "--json"]) == 0
            assert json.loads(capsys.readouterr().out)["project_version"] == 1
            assert main(["status", project, "--state-root", str(state), "--no-start", "--json"]) == 0
            status = json.loads(capsys.readouterr().out)
            assert status["result"]["report"]["project_status"] == "ready"
            assert status["result"]["report"]["tasks"]["total"] == 2
            assert main(["report", project, "--state-root", str(state), "--no-start", "--json"]) == 0
            report = json.loads(capsys.readouterr().out)
            artifact = report["result"]["artifact"]
            assert (state / artifact["relative_path"]).is_file()
            assert _git(repository, "rev-parse", "HEAD") == initial
            assert _git(repository, "status", "--porcelain") == ""
            assert process.wait(timeout=8) == 0
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)
