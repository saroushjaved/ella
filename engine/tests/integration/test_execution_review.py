"""Deterministic conductor receipts, never a model, repository, or conductor."""
import io
import time
from uuid import uuid4

import pytest

from localforge.conductor.ipc import ControlResponse
from localforge.integration.protocol import ProtocolError, decode, validate_request
from localforge.integration.real_engine import RealEngine


class Fixture:
    def __init__(self, state="ready"):
        self.output = io.BytesIO()
        self.project = uuid4()
        self.task = uuid4()
        self.engine = RealEngine(self.project, self, self.output, 0.003)
        self.status = state
        self.operations = []
        self.requests = []
        self.omitted = 0
        self.tip = "a" * 64
        self.integrated = 0

    def __call__(self, request):
        self.requests.append(request)
        result = {}
        status = "completed"
        if request.command == "inspect":
            assert request.arguments == {"desktop_review": True}
            result = {"objective_sha256": "f" * 64, "plan_sha256": self.tip,
                      "profile": "python_cli", "omitted": self.omitted,
                      "steps": [{"id": str(self.task), "status": "pending", "kind": "implementation",
                                 "scope": ["example.py"], "requires": [], "checks": ["pytest"]}],
                      "attempts": [], "changes": []}
        elif request.command == "status":
            result = {"report": {"project_status": self.status, "budget": {"supervisor_enabled": False},
                       "tasks": {"total": 1, "by_state": {"integrated": self.integrated}},
                       "ignored": "SECRET"}, "operations": self.operations}
        elif request.command in ("pause", "cancel"):
            assert request.expected_version == 1
            self.operations[0]["status"] = "completed"
            self.status = "paused" if request.command == "pause" else "cancelled"
        else:
            assert request.command in ("plan", "run", "resume")
            assert not request.arguments and request.expected_version == 1
            status = "accepted"
            self.operations.insert(0, {"operation_id": str(request.operation_id), "status": status,
                                       "command": request.command})
        return ControlResponse(operation_id=request.operation_id, project_id=self.project, project_version=1,
                               status=status, result=result)

    def send(self, kind, **values):
        self.engine.handle({"protocol_version": 1, "request_id": kind + "-1", "type": kind, **values})

    def start(self):
        self.send("prepare", review=True)
        self.send("start", confirmed=True, task="SECRET", scenario="success", expected_project_version=1)

    def frames(self, kind):
        return [event for line in self.output.getvalue().splitlines(keepends=True)
                if (event := decode(line))["type"] == kind]

    def wait(self, kind, count=1):
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            if len(events := self.frames(kind)) >= count:
                return events[-1]
            time.sleep(0.002)
        pytest.fail(f"Timed out waiting for {kind}")


@pytest.mark.parametrize("kind", ["pause", "observe", "plan", "recover", "prepare"])
def test_control_frames_cannot_select_commands_paths_or_projects(kind):
    with pytest.raises(ProtocolError):
        validate_request({"protocol_version": 1, "request_id": "x", "type": kind,
                          "command": "run", "project_id": str(uuid4()), "path": "target"})


def test_plan_only_with_fresh_review_and_separate_execution_approval():
    f = Fixture("draft")
    f.send("plan", confirmed=True, expected_project_version=1)
    assert f.wait("failure")["code"] == "stale_confirmation"
    f.send("prepare", review=True)
    assert f.wait("project_snapshot")["plan_allowed"] is True
    f.send("plan", confirmed=True, expected_project_version=1)
    f.wait("progress")
    f.status = "ready"
    f.operations[0]["status"] = "completed"
    f.wait("planned")
    assert f.engine.active_request is None
    assert not any(request.command in ("run", "resume") for request in f.requests)


def test_incomplete_or_changed_review_refuses_submission():
    for change in ("omitted", "changed"):
        f = Fixture()
        if change == "omitted":
            f.omitted = 1
        f.send("prepare", review=True)
        if change == "changed":
            f.tip = "c" * 64
        assert f.wait("project_snapshot")["run_allowed"] is (change == "changed")
        f.send("start", confirmed=True, task="demo", scenario="success", expected_project_version=1)
        assert f.wait("failure")["code"] == "stale_confirmation"
        assert not any(request.command == "run" for request in f.requests)


def test_heartbeats_pause_and_safe_resumption():
    f = Fixture()
    f.start()
    assert "example.py" in f.wait("project_snapshot")["review"]
    assert f.wait("progress", 3)["sequence"] >= 3
    f.send("pause", target_request_id="start-1")
    assert f.wait("pause_ack")["accepted"]
    f.wait("paused")
    assert b"SECRET" not in f.output.getvalue()
    f.start()
    assert f.operations[0]["command"] == "resume"
    f.send("cancel", target_request_id="start-1")
    f.wait("cancelled")


def test_reconnect_observes_without_replaying_or_cancelling_replacement():
    f = Fixture("running")
    f.operations = [{"operation_id": str(uuid4()), "command": "run", "status": "accepted"}]
    f.send("prepare", review=True)
    assert f.wait("project_snapshot")["observe_allowed"]
    f.send("observe", expected_project_version=1)
    f.wait("progress")
    f.operations[0]["operation_id"] = str(uuid4())
    f.send("cancel", target_request_id="observe-1")
    assert not f.wait("cancel_ack")["accepted"]
    f.wait("failure")
    assert all(request.command in ("status", "inspect") for request in f.requests)


def test_interrupted_project_recovery_requires_explicit_approval():
    f = Fixture("running")
    f.operations = [{"operation_id": str(uuid4()), "command": "run", "status": "failed",
                     "error_type": "operation_interrupted"}]
    f.send("prepare", review=True)
    assert f.wait("project_snapshot")["recover_allowed"]
    f.send("recover", expected_project_version=1, confirmed=False)
    assert f.wait("failure")["code"] == "confirmation_required"
    f.send("prepare", review=True)
    f.send("recover", expected_project_version=1, confirmed=True)
    assert f.operations[0]["command"] == "resume"
    f.send("cancel", target_request_id="recover-1")
    f.wait("cancelled")


def test_failed_receipt_ends_even_when_state_still_ready():
    f = Fixture()
    f.start()
    f.operations[0].update(status="failed", error_type="repository_diverged")
    assert f.wait("failure")["code"] == "repository_diverged"
    assert f.engine.active_request is None


def test_no_success_until_receipt_settles_and_all_tasks_integrated():
    f = Fixture()
    f.start()
    f.status = "succeeded"
    f.wait("progress", 2)
    assert not f.frames("success")
    f.operations[0]["status"] = "completed"
    assert f.wait("failure")["code"] == "incomplete_evidence"
    assert not f.frames("success")
