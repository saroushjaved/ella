from __future__ import annotations

import argparse
import os
import sys
import threading
import time
from typing import Any

from .protocol import PROTOCOL_VERSION, ProtocolError, SCENARIOS, decode, encode, validate_request

class FakeEngine:
    def __init__(self, out=None, step_seconds: float = 0.08, exit_process=None):
        self.out = out or sys.stdout.buffer
        self.step_seconds = step_seconds
        self.lock = threading.Lock()
        self.active: dict[str, threading.Event] = {}
        self.terminal: set[str] = set()
        self.stopping = False
        self.exit_process = exit_process

    def send(self, message: dict[str, Any]) -> None:
        with self.lock:
            self.out.write(encode(message)); self.out.flush()

    def event(self, rid: str, kind: str, **fields: Any) -> None:
        self.send({"protocol_version": PROTOCOL_VERSION, "request_id": rid, "type": kind, **fields})

    def handle(self, message: dict[str, Any]) -> None:
        validate_request(message); rid, kind = message["request_id"], message["type"]
        if kind == "hello":
            self.event(rid, "hello", capabilities=["progress", "cancellation"], scenarios=list(SCENARIOS), simulation=True)
        elif kind == "start":
            if self.active:
                self.event(rid, "failure", code="busy", message="A simulated task is already active."); return
            cancel = threading.Event(); self.active[rid] = cancel
            self.event(rid, "accepted", sequence=0)
            threading.Thread(target=self.run_task, args=(rid, message["scenario"], cancel), daemon=True).start()
        elif kind == "cancel":
            target = message["target_request_id"]; accepted = target in self.active and target not in self.terminal
            if accepted: self.active[target].set()
            self.event(rid, "cancel_ack", target_request_id=target, accepted=accepted)
        elif kind == "shutdown":
            for value in self.active.values(): value.set()
            self.event(rid, "shutdown_ack"); self.stopping = True

    def finish(self, rid: str, kind: str, **fields: Any) -> None:
        with self.lock:
            if rid in self.terminal: return
            self.terminal.add(rid)
            self.out.write(encode({"protocol_version": PROTOCOL_VERSION, "request_id": rid, "type": kind, **fields})); self.out.flush()
        self.active.pop(rid, None)

    def run_task(self, rid: str, scenario: str, cancel: threading.Event) -> None:
        if scenario == "disconnect":
            time.sleep(self.step_seconds); self.stopping = True
            if self.exit_process: self.exit_process(3)
            return
        if scenario == "malformed":
            time.sleep(self.step_seconds); self.out.write(b"{not-json}\n"); self.out.flush(); return
        if scenario == "timeout":
            return
        for sequence, percent in enumerate((20, 50, 80), 1):
            time.sleep(self.step_seconds)
            if cancel.is_set(): self.finish(rid, "cancelled", code="cancelled", message="Simulation cancelled."); return
            self.event(rid, "progress", sequence=sequence, percent=percent, message=f"Simulation step {sequence} of 3")
        time.sleep(self.step_seconds)
        if cancel.is_set(): self.finish(rid, "cancelled", code="cancelled", message="Simulation cancelled.")
        elif scenario == "failure": self.finish(rid, "failure", code="simulated_failure", message="Deterministic simulated failure.")
        else: self.finish(rid, "success", result={"summary": "Deterministic simulation completed.", "mutations": 0})

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="ELLA deterministic fake engine")
    parser.add_argument("--step-ms", type=int, default=80)
    args = parser.parse_args(argv)
    engine = FakeEngine(step_seconds=max(1, args.step_ms) / 1000, exit_process=os._exit)
    for frame in sys.stdin.buffer:
        try: engine.handle(decode(frame))
        except ProtocolError as exc:
            rid = "protocol"
            engine.event(rid, "failure", code=str(exc), message="Invalid protocol message.")
            if str(exc) == "version_mismatch": return 2
        if engine.stopping: break
    return 0

if __name__ == "__main__": raise SystemExit(main())
