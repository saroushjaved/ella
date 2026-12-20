"""Deterministic, model-free assistant endpoint for desktop lifecycle tests."""
from __future__ import annotations

import argparse
import os
import sys
import threading
import time
from typing import Any

from .assistant_protocol import (
    AssistantProtocolError, MAX_FRAME_BYTES, PROTOCOL_VERSION, decode, encode, validate_request,
)


class FakeAssistant:
    def __init__(self, out=None, step_seconds: float = 0.04, exit_process=None):
        self.out, self.step_seconds = out or sys.stdout.buffer, step_seconds
        self.exit_process = exit_process
        self.lock, self.active = threading.RLock(), {}
        self.ignore_cancel = False
        self.stopping = False

    def event(self, request_id: str, kind: str, **fields: Any) -> None:
        with self.lock:
            if kind == "chunk" and request_id not in self.active:
                return
            self.out.write(encode({"protocol_version": PROTOCOL_VERSION, "request_id": request_id,
                                   "type": kind, **fields})); self.out.flush()

    def handle(self, message: dict[str, Any]) -> None:
        validate_request(message); request_id, kind = message["request_id"], message["type"]
        if kind == "hello":
            self.event(request_id, "hello", simulation=True, capabilities=["streaming", "cancellation", "citations", "assistant-turn-options"])
        elif kind == "chat":
            if self.active:
                self.event(request_id, "failure", code="busy", message="A simulated answer is already active."); return
            self.ignore_cancel = message.get("simulation_scenario") == "cancel_timeout"
            cancel = threading.Event(); self.active[request_id] = cancel
            self.event(request_id, "accepted", sequence=0)
            threading.Thread(target=self.run, args=(request_id, message, cancel), daemon=True).start()
        elif kind == "cancel":
            with self.lock:
                target = message["target_request_id"]
                accepted = target in self.active
                self.event(request_id, "cancel_ack", target_request_id=target, accepted=accepted)
                if accepted and not self.ignore_cancel:
                    self.active[target].set()
                    self.finish(target, "cancelled", code="cancelled", message="Answer cancelled.")
        elif kind == "shutdown":
            with self.lock:
                for cancel in self.active.values():
                    cancel.set()
                self.active.clear()
                self.event(request_id, "shutdown_ack")
                self.stopping = True

    def finish(self, request_id: str, kind: str, **fields: Any) -> None:
        with self.lock:
            if self.active.pop(request_id, None) is not None:
                self.event(request_id, kind, **fields)

    def run(self, request_id: str, message: dict[str, Any], cancel: threading.Event) -> None:
        scenario = message.get("simulation_scenario", "success")
        if scenario == "disconnect":
            time.sleep(self.step_seconds); self.stopping = True
            if self.exit_process: self.exit_process(3)
            return
        if scenario == "malformed":
            time.sleep(self.step_seconds); self.out.write(b"{not-json}\n"); self.out.flush(); return
        if scenario == "oversized":
            time.sleep(self.step_seconds)
            self.out.write(b"x" * MAX_FRAME_BYTES + b"\n")
            self.out.flush()
            return
        if scenario in ("timeout", "cancel_timeout"): return
        chunks = ("This is a ", "deterministic cited ", "assistant answer.")
        options = message.get("options")
        if options and options["intent"] == "chat":
            history = options["history"]
            chunks = ("Test conversation response.",) if not history else ("Earlier you said: ", history[-2]["text"][:512])
        for sequence, text in enumerate(chunks, 1):
            time.sleep(self.step_seconds)
            if cancel.is_set(): return
            self.event(request_id, "chunk", sequence=sequence, text=text)
            if scenario == "idle_timeout":
                return
        time.sleep(self.step_seconds)
        if cancel.is_set(): return
        elif scenario == "failure": self.finish(request_id, "failure", code="simulated_failure", message="Deterministic assistant failure.")
        else:
            citations = [{"excerpt_id": item["id"]} for item in message["contexts"][:2]]
            self.finish(request_id, "success", answer="".join(chunks), citations=citations,
                        provider="fake", model="deterministic-assistant",
                        **({"route_reason": "simulation", "external_attempt": False, "complexity": "routine",
                            "input_bytes": len(message["prompt"].encode("utf-8")),
                            "max_output_tokens": 1024, "history_pairs_trimmed": 0} if options else {}))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="ELLA deterministic fake assistant")
    parser.add_argument("--step-ms", type=int, default=40)
    args = parser.parse_args(argv)
    endpoint = FakeAssistant(step_seconds=max(1, args.step_ms) / 1000, exit_process=os._exit)
    while frame := sys.stdin.buffer.readline(MAX_FRAME_BYTES + 1):
        request_id = "protocol"
        try:
            request = decode(frame)
            request_id = request["request_id"]
            endpoint.handle(request)
        except AssistantProtocolError as exc:
            endpoint.event(request_id, "failure", code=str(exc), message="Invalid assistant protocol message.")
            if str(exc) in ("invalid_frame", "version_mismatch"): return 2
        if endpoint.stopping: break
    return 0


if __name__ == "__main__": raise SystemExit(main())
