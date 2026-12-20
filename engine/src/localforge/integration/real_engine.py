"""ELLA bridge to one authenticated LocalForge project.

No UI repository, path, command, plan payload or project creation is accepted.
Only explicit version-bound approvals may queue planning, run or recovery.
"""
from __future__ import annotations

import argparse
import sys
import threading
from pathlib import Path
from typing import Any, Callable
from uuid import UUID, uuid4

from localforge.conductor.ipc import ControlRequest, ControlResponse, IPCError, request
from localforge.conductor.owner_lock import StateRootOwner
from localforge.errors import LocalForgeError
from localforge.integration.execution_review import digest, label, plan_text, telemetry
from localforge.integration.protocol import PROTOCOL_VERSION, ProtocolError, decode, encode, validate_request

TERMINAL = {"succeeded": "success", "failed": "failure", "cancelled": "cancelled"}
IN_PROGRESS = {"running", "verifying", "pausing"}
CONTROL_ERRORS = (IPCError, KeyError, TypeError, ValueError, LocalForgeError, AttributeError)


def _operations(response: ControlResponse) -> list[dict]:
    return [op for op in response.result.get("operations", ())
            if op["command"] in {"plan", "run", "resume", "build"}]


def _active(response: ControlResponse) -> dict | None:
    return next((op for op in _operations(response) if op["status"] == "accepted"), None)


def _recoverable(response: ControlResponse) -> bool:
    # Startup converts every pending/accepted receipt to interrupted. A genuinely
    # active run must be observed, never re-issued after reconnecting.
    return (response.result["report"]["project_status"] in IN_PROGRESS and not _active(response)
            and any(op.get("error_type") == "operation_interrupted" for op in _operations(response)))


class RealEngine:
    def __init__(self, project_id: UUID | None, control: Callable[[ControlRequest], ControlResponse],
                 out=None, poll_seconds: float = 0.5):
        self.project_id, self.control = project_id, control
        self.out, self.poll_seconds = out or sys.stdout.buffer, poll_seconds
        self.lock, self.stop = threading.RLock(), threading.Event()
        self.active_request: str | None = None
        self.operation_id: str | None = None
        self.control_pending = False
        self.approved_review: tuple[int, str, str] | None = None
        self.review_required = False

    def send(self, rid: str, kind: str, **fields: Any) -> None:
        with self.lock:
            self.out.write(encode({"protocol_version": PROTOCOL_VERSION, "request_id": rid,
                                   "type": kind, **fields}))
            self.out.flush()

    def status(self) -> ControlResponse:
        if self.project_id is None:
            raise ValueError("project_not_selected")
        return self.control(ControlRequest(operation_id=uuid4(), command="status", project_id=self.project_id))

    def projects(self) -> ControlResponse:
        return self.control(ControlRequest(operation_id=uuid4(), command="projects"))

    def review(self, version: int) -> dict:
        snapshot = self.control(ControlRequest(operation_id=uuid4(), command="inspect",
            project_id=self.project_id, arguments={"desktop_review": True}))
        if snapshot.status != "completed" or snapshot.project_version != version:
            raise ValueError("review_unavailable")
        return snapshot.result

    def prepare(self, rid: str, with_review: bool) -> None:
        self.approved_review = None
        self.review_required |= with_review
        response = self.status()
        if response.status == "failed":
            self.send(rid, "failure", code=response.error_type or "status_failed",
                      message="LocalForge status is unavailable.")
            return
        report = response.result["report"]
        state, version = report["project_status"], response.project_version
        tasks = report.get("tasks", {"total": 0, "by_state": {}})
        extra = {}
        runnable = state in {"ready", "paused"} and not _active(response)
        if with_review:
            review = self.review(version)
            detail, complete = plan_text(review)
            objective = digest(review["objective_sha256"])
            active = _active(response)
            runnable = runnable and complete and bool(tasks["total"])
            extra = {
                "review": detail, "telemetry": telemetry(response.result), "objective_sha256": objective,
                "plan_allowed": state == "draft" and not active,
                "observe_allowed": bool(active),
                "recover_allowed": _recoverable(response) and complete and bool(tasks["total"]),
                "supervisor_enabled": report["budget"]["supervisor_enabled"],
            }
            if runnable or extra["plan_allowed"] or extra["recover_allowed"]:
                self.approved_review = (version, objective, digest(review["plan_sha256"]))
        self.send(rid, "project_snapshot", project_id=str(self.project_id), project_status=state,
                  project_version=version, run_allowed=runnable, tasks=tasks, **extra)

    def handle(self, message: dict[str, Any]) -> None:
        validate_request(message)
        rid, kind = message["request_id"], message["type"]
        if kind == "hello":
            try:
                response = self.status() if self.project_id else self.projects()
                available = response.status != "failed"
                code = response.error_type if not available else None
            except IPCError:
                available, code = False, "conductor_unavailable"
            self.send(rid, "hello", capabilities=["progress", "cancellation", "durable_status",
                "review", "pause", "plan", "observe", "recover"], scenarios=[],
                simulation=False, engine_available=available, error_code=code)
            return
        if kind == "shutdown":
            self.stop.set()
            self.send(rid, "shutdown_ack")
            return
        if kind in {"pause", "cancel"}:
            self.stop_work(rid, kind, message["target_request_id"])
            return
        try:
            if kind == "projects":
                response = self.projects()
                if response.status == "failed":
                    self.send(rid, "failure", code=response.error_type or "catalog_failed",
                              message="LocalForge project discovery failed.")
                else:
                    self.send(rid, "projects", projects=response.result.get("projects", []),
                              has_more=response.result.get("has_more", False))
            elif self.project_id is None:
                self.send(rid, "failure", code="project_required", message="Select a LocalForge project first.")
            elif self.active_request:
                self.send(rid, "failure", code="busy", message="A LocalForge project is already being observed.")
            elif kind == "prepare":
                self.prepare(rid, message.get("review", False))
            else:
                self.start(message)
        except CONTROL_ERRORS:
            self.send(rid, "failure", code="conductor_unavailable",
                      message="LocalForge could not confirm the request. Refresh status before retrying.")

    def start(self, message: dict[str, Any]) -> None:
        rid, kind = message["request_id"], message["type"]
        snapshot, self.approved_review = self.approved_review, None
        if kind != "observe" and message.get("confirmed") is not True:
            self.send(rid, "failure", code="confirmation_required", message="Explicit confirmation is required.")
            return
        version = message.get("expected_project_version")
        if type(version) is not int:
            self.send(rid, "failure", code="snapshot_required", message="Refresh status before confirming.")
            return
        status = self.status()
        if status.status == "failed":
            self.send(rid, "failure", code=status.error_type or "status_failed",
                      message="LocalForge status is unavailable.")
            return
        report = status.result["report"]
        state, active = report["project_status"], _active(status)
        if status.project_version != version:
            self.send(rid, "failure", code="stale_confirmation", message="Project changed. Confirm again.")
            return
        if kind == "observe":
            if not active:
                self.send(rid, "failure", code="not_active", message="Operation ended. Refresh project status.")
                return
            op_id, command = active["operation_id"], active["command"]
        else:
            if self.review_required or kind in {"plan", "recover"}:
                review = self.review(version)
                if snapshot != (version, review["objective_sha256"], review["plan_sha256"]):
                    self.send(rid, "failure", code="stale_confirmation", message="Refresh review and confirm again.")
                    return
            if active:
                self.send(rid, "failure", code="busy", message="The selected project has an active operation.")
                return
            if kind == "plan" and state == "draft":
                command = "plan"
            elif kind == "recover" and _recoverable(status):
                command = "resume"
            elif kind == "start" and state in {"ready", "paused"}:
                command = "resume" if state == "paused" else "run"
            else:
                self.send(rid, "failure", code="project_not_runnable", message="Refresh and review project state.")
                return
            request = ControlRequest(operation_id=uuid4(), command=command,
                                     project_id=self.project_id, expected_version=version)
            response = self.control(request)
            if response.status == "failed":
                self.send(rid, "failure", code=response.error_type or "run_failed",
                          message="LocalForge rejected this operation.")
                return
            op_id = str(request.operation_id)
        with self.lock:
            self.active_request, self.operation_id, self.control_pending = rid, op_id, False
            self.send(rid, "accepted", sequence=0, operation_id=op_id)
        threading.Thread(target=self.poll, args=(rid, op_id, command), daemon=True).start()

    def stop_work(self, rid: str, kind: str, target: str) -> None:
        accepted = False
        if target == self.active_request and not self.control_pending:
            try:
                status = self.status()
                active = _active(status)
                # A late stop must never be transferred to a replacement operation.
                matching = ("operations" not in status.result or
                            (active and active["operation_id"] == self.operation_id))
                if (target == self.active_request and status.status == "completed" and matching
                        and status.project_version is not None):
                    response = self.control(ControlRequest(operation_id=uuid4(), command=kind,
                        project_id=self.project_id, expected_version=status.project_version))
                    accepted = response.status != "failed"
                    self.control_pending = accepted
            except CONTROL_ERRORS:
                pass
        self.send(rid, kind + "_ack", target_request_id=target, accepted=accepted)

    def finish(self, rid: str, kind: str, **fields) -> None:
        with self.lock:
            if rid != self.active_request:
                return
            self.send(rid, kind, **fields)
            self.active_request = self.operation_id = None
            self.control_pending = False

    def poll(self, rid: str, op_id: str, command: str) -> None:
        sequence = prior = 0
        while not self.stop.wait(self.poll_seconds) and self.active_request == rid:
            try:
                response = self.status()
                if response.status == "failed":
                    raise ValueError("status_failed")
                report = response.result["report"]
                state, tasks = report["project_status"], report["tasks"]
                total = int(tasks["total"])
                integrated = int(tasks["by_state"].get("integrated", 0))
                if not 0 <= integrated <= total:
                    raise ValueError("bad_counts")
                op = next((item for item in _operations(response) if item["operation_id"] == op_id), None)
                if op is None and "operations" in response.result:
                    raise ValueError("receipt_unavailable")
                detail = telemetry(response.result)
                if op and op["status"] == "failed":
                    code = label(op.get("error_type"))
                    kind = "cancelled" if code == "operation_cancelled" else "failure"
                    self.finish(rid, kind, code=code, message="LocalForge operation stopped.", telemetry=detail)
                    return
                pending = op and op["status"] in {"accepted", "pending"}
                if not pending and command == "plan" and state == "ready":
                    self.finish(rid, "planned", message="Plan prepared. Review and authorize separately.",
                                telemetry=detail)
                    return
                if not pending and state in TERMINAL:
                    if state == "succeeded" and total and total == integrated:
                        self.finish(rid, "success", result={"summary": "LocalForge completed final verification.",
                            "project_id": str(self.project_id)}, telemetry=detail)
                    else:
                        code = "incomplete_evidence" if state == "succeeded" else f"project_{state}"
                        self.finish(rid, "cancelled" if state == "cancelled" else "failure", code=code,
                                    message="LocalForge did not complete this project.", telemetry=detail)
                    return
                if state == "paused" and not pending:
                    self.finish(rid, "paused", message="Paused. Review blockers before resuming.", telemetry=detail)
                    return
                if op and not pending:
                    self.finish(rid, "failure", code="incomplete_operation",
                                message="Operation ended without a verifiable result.", telemetry=detail)
                    return
                sequence += 1
                # Emit heartbeats even while a single long-running step has made no
                # percentage progress. Only a verified terminal result reaches 100.
                prior = max(prior, min(99, (integrated * 100 // total) if total else 0))
                self.send(rid, "progress", sequence=sequence, percent=prior, project_version=response.project_version,
                          message=f"LocalForge · {label(command)} · {label(state)}", telemetry=detail)
            except CONTROL_ERRORS:
                self.finish(rid, "failure", code="conductor_disconnected",
                            message="Lost contact with LocalForge. Work may continue. Reconnect to inspect status.")
                return


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="ELLA bridge to an existing LocalForge project")
    parser.add_argument("--state-root", required=True)
    parser.add_argument("--project-id", type=UUID)
    parser.add_argument("--poll-ms", type=int, default=500)
    args = parser.parse_args(argv)
    if args.project_id is not None and args.project_id.version != 4:
        parser.error("project-id must be UUID4")
    endpoint = StateRootOwner(Path(args.state_root).resolve()).pipe_endpoint
    engine = RealEngine(args.project_id, lambda value: request(endpoint, value),
                        poll_seconds=max(50, args.poll_ms) / 1000)
    for frame in sys.stdin.buffer:
        try:
            engine.handle(decode(frame))
        except ProtocolError:
            engine.send("protocol", "failure", code="invalid_protocol", message="Invalid protocol message.")
        if engine.stop.is_set():
            break
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
