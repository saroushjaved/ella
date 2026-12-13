"""ELLA bridge to one preconfigured LocalForge project.

The bridge exposes no repository, path, shell, plan, or initialization controls.
It connects to the existing authenticated conductor pipe and requires explicit
confirmation before run/resume. Tests inject the control callable and never
start model work.
"""
from __future__ import annotations

import argparse
import sys
import threading
import time
from typing import Any, Callable
from uuid import UUID, uuid4

from localforge.conductor.ipc import ControlRequest, ControlResponse, IPCError, request
from localforge.conductor.owner_lock import StateRootOwner
from localforge.integration.protocol import PROTOCOL_VERSION, ProtocolError, decode, encode, validate_request

TERMINAL = {"succeeded": "success", "failed": "failure", "cancelled": "cancelled"}

class RealEngine:
    def __init__(self, project_id: UUID | None, control: Callable[[ControlRequest], ControlResponse], out=None, poll_seconds: float = 0.5):
        self.project_id, self.control = project_id, control
        self.out, self.poll_seconds = out or sys.stdout.buffer, poll_seconds
        self.lock, self.stop = threading.Lock(), threading.Event()
        self.active_request: str | None = None
        self.terminal: set[str] = set()

    def send(self, rid: str, kind: str, **fields: Any) -> None:
        with self.lock:
            self.out.write(encode({"protocol_version": PROTOCOL_VERSION, "request_id": rid, "type": kind, **fields})); self.out.flush()

    def status(self) -> ControlResponse:
        if self.project_id is None:
            raise ValueError("project_not_selected")
        return self.control(ControlRequest(operation_id=uuid4(), command="status", project_id=self.project_id))

    def projects(self) -> ControlResponse:
        return self.control(ControlRequest(operation_id=uuid4(), command="projects"))

    def handle(self, message: dict[str, Any]) -> None:
        validate_request(message); rid, kind = message["request_id"], message["type"]
        if kind == "hello":
            try:
                response = self.status() if self.project_id else self.projects(); available = response.status != "failed"
                code = response.error_type if not available else None
            except IPCError:
                available, code = False, "conductor_unavailable"
            self.send(rid, "hello", capabilities=["progress", "cancellation", "durable_status"], scenarios=[], simulation=False, engine_available=available, error_code=code)
            return
        if kind == "projects":
            try:
                response = self.projects()
                if response.status == "failed":
                    self.send(rid, "failure", code=response.error_type or "catalog_failed", message="LocalForge project discovery failed.")
                else:
                    self.send(rid, "projects", projects=response.result.get("projects", []), has_more=response.result.get("has_more", False))
            except IPCError:
                self.send(rid, "failure", code="conductor_unavailable", message="LocalForge conductor is unavailable.")
            return
        if kind == "prepare":
            if self.project_id is None:
                self.send(rid, "failure", code="project_required", message="Select a LocalForge project first."); return
            try:
                response = self.status()
                if response.status == "failed":
                    self.send(rid, "failure", code=response.error_type or "status_failed", message="LocalForge status is unavailable."); return
                report = response.result["report"]; state = report["project_status"]
                tasks = report.get("tasks", {"total": 0, "by_state": {}})
                self.send(rid, "project_snapshot", project_id=str(self.project_id), project_status=state,
                          project_version=response.project_version, run_allowed=state in {"ready", "paused"}, tasks=tasks)
            except (IPCError, KeyError, TypeError, ValueError):
                self.send(rid, "failure", code="conductor_unavailable", message="LocalForge status could not be refreshed.")
            return
        if kind == "start":
            if self.project_id is None:
                self.send(rid, "failure", code="project_required", message="Select a LocalForge project first."); return
            if message.get("confirmed") is not True:
                self.send(rid, "failure", code="confirmation_required", message="Real execution requires explicit confirmation."); return
            expected_version = message.get("expected_project_version")
            if type(expected_version) is not int:
                self.send(rid, "failure", code="snapshot_required", message="Refresh project status before confirming execution."); return
            if self.active_request:
                self.send(rid, "failure", code="busy", message="A LocalForge project is already being observed."); return
            try:
                status = self.status()
                if status.status == "failed":
                    self.send(rid, "failure", code=status.error_type or "status_failed", message="LocalForge status is unavailable."); return
                report = status.result["report"]; state = report["project_status"]
                if status.project_version != expected_version:
                    self.send(rid, "failure", code="stale_confirmation", message="Project state changed. Refresh status and confirm again."); return
                if state in TERMINAL:
                    self.finish(rid, state, report); return
                if state not in {"ready", "paused", "running", "verifying", "pausing"}:
                    self.send(rid, "failure", code="project_not_runnable", message="The configured project is not runnable."); return
                if state in {"ready", "paused"}:
                    command = "resume" if state == "paused" else "run"
                    response = self.control(ControlRequest(operation_id=uuid4(), command=command, project_id=self.project_id, expected_version=expected_version))
                    if response.status == "failed":
                        self.send(rid, "failure", code=response.error_type or "run_failed", message="LocalForge rejected the run request."); return
                self.active_request = rid; self.send(rid, "accepted", sequence=0)
                threading.Thread(target=self.poll, args=(rid,), daemon=True).start()
            except (IPCError, KeyError, TypeError, ValueError):
                self.send(rid, "failure", code="conductor_unavailable", message="LocalForge could not be reached.")
            return
        if kind == "cancel":
            accepted = message["target_request_id"] == self.active_request
            if accepted:
                try:
                    status = self.status()
                    response = self.control(ControlRequest(operation_id=uuid4(), command="cancel", project_id=self.project_id, expected_version=status.project_version))
                    accepted = response.status != "failed"
                except (IPCError, KeyError, TypeError, ValueError): accepted = False
            self.send(rid, "cancel_ack", target_request_id=message["target_request_id"], accepted=accepted)
            return
        if kind == "shutdown":
            self.stop.set(); self.send(rid, "shutdown_ack")

    def poll(self, rid: str) -> None:
        sequence, prior = 0, -1
        while not self.stop.wait(self.poll_seconds):
            try:
                response = self.status(); report = response.result["report"]
                if response.status == "failed": raise ValueError
                state = report["project_status"]
                if state in TERMINAL: self.finish(rid, state, report); return
                tasks = report.get("tasks", {}); total = int(tasks.get("total", 0)); integrated = int(tasks.get("by_state", {}).get("integrated", 0))
                percent = min(99, (integrated * 100 // total) if total else 0)
                if percent != prior:
                    sequence += 1; prior = percent
                    self.send(rid, "progress", sequence=sequence, percent=percent, project_version=response.project_version, message=f"LocalForge project is {state}.")
            except (IPCError, KeyError, TypeError, ValueError):
                self.send(rid, "failure", code="conductor_disconnected", message="LocalForge disconnected before completion."); self.active_request = None; return

    def finish(self, rid: str, state: str, report: dict[str, Any]) -> None:
        if rid in self.terminal: return
        self.terminal.add(rid); kind = TERMINAL[state]
        if kind == "success": self.send(rid, kind, result={"summary": "LocalForge project completed successfully.", "project_id": str(self.project_id)})
        else: self.send(rid, kind, code=f"project_{state}", message=f"LocalForge project ended as {state}.")
        self.active_request = None

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="ELLA bridge to an existing LocalForge project")
    parser.add_argument("--state-root", required=True)
    parser.add_argument("--project-id", type=UUID)
    parser.add_argument("--poll-ms", type=int, default=500)
    args = parser.parse_args(argv)
    if args.project_id is not None and args.project_id.version != 4: parser.error("project-id must be UUID4")
    endpoint = StateRootOwner(__import__("pathlib").Path(args.state_root).resolve()).pipe_endpoint
    engine = RealEngine(args.project_id, lambda value: request(endpoint, value), poll_seconds=max(50, args.poll_ms) / 1000)
    for frame in sys.stdin.buffer:
        try: engine.handle(decode(frame))
        except ProtocolError:
            engine.send("protocol", "failure", code="invalid_protocol", message="Invalid protocol message.")
        if engine.stop.is_set(): break
    return 0

if __name__ == "__main__": raise SystemExit(main())
