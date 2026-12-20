"""Configured assistant endpoint; the desktop remains retrieval and persistence authority."""
from __future__ import annotations

import argparse
import os
import sys
import threading
import time
from collections import deque
from typing import Any, Protocol

from .assistant_protocol import (
    AssistantProtocolError, MAX_FRAME_BYTES, PROTOCOL_VERSION, decode, encode, validate_answer,
    validate_request,
)
from .hybrid_assistant import HybridAssistantProvider
from .assistant_routing import choose_route, sensitive
from .assistant_provider import (
    AssistantProviderError, AssistantProviderResult, CancellableJsonTransport, LocalAssistantProvider,
    ResponsesAssistantProvider, TurnCancellation,
)


class Provider(Protocol):
    def complete(self,prompt: str,contexts: list[dict[str,Any]],memories: list[dict[str,Any]])->AssistantProviderResult: ...


class AssistantEngine:
    def __init__(self,provider: Provider | HybridAssistantProvider,out=None):
        self.provider,self.out=provider,out or sys.stdout.buffer
        self.lock = threading.RLock()
        self.active: dict[str, threading.Event] = {}
        self.terminal: deque[str] = deque(maxlen=256)
        self.workers: set[threading.Thread] = set()
        self.stopping = False

    @staticmethod
    def frame(request_id: str, kind: str, **fields: Any) -> bytes:
        return encode({"protocol_version": PROTOCOL_VERSION, "request_id": request_id,
                       "type": kind, **fields})

    def write(self, frame: bytes) -> None:
        try:
            self.out.write(frame)
            self.out.flush()
        except OSError:
            # No peer remains to receive a failure. Stop all outstanding work.
            self.stopping = True
            for token in self.active.values():
                token.set()
            self.active.clear()
            raise

    def event(self,request_id: str,kind: str,**fields: Any)->None:
        with self.lock:
            if kind in ("chunk", "progress") and request_id not in self.active:
                return
            self.write(self.frame(request_id, kind, **fields))

    def finish(self, request_id: str, kind: str, *, token: threading.Event | None = None,
               encoded: bytes | None = None, **fields: Any) -> None:
        with self.lock:
            if request_id not in self.active or (token and self.active[request_id] is not token):
                return
            try:
                try:
                    frame = encoded or self.frame(request_id, kind, **fields)
                except AssistantProtocolError:
                    frame = self.frame(request_id, "failure", code="invalid_answer",
                                       message="The answer could not be encoded.")
                self.write(frame)
            finally:
                self.active.pop(request_id, None)
                self.terminal.append(request_id)

    def handle(self,message: dict[str,Any])->None:
        validate_request(message);request_id,kind=message["request_id"],message["type"]
        if kind=="hello":self.event(request_id,"hello",simulation=False,capabilities=["streaming","cancellation","citations","assistant-turn-options"]);return
        with self.lock:
            if kind == "chat":
                self.workers = {worker for worker in self.workers if worker.is_alive()}
                if self.active or request_id in self.terminal or len(self.workers) >= 4 or self.stopping:
                    self.event(request_id, "failure", code="busy", message="Request unavailable.")
                    return
                cancel = TurnCancellation()
                self.active[request_id] = cancel
                self.event(request_id, "accepted", sequence=0)
                try:
                    worker = threading.Thread(target=self.run, args=(request_id, message, cancel), daemon=True)
                    worker.start()
                    self.workers.add(worker)
                except RuntimeError:
                    self.finish(request_id, "failure", code="worker_unavailable",
                                message="The assistant worker could not start.")
            elif kind == "cancel":
                target = message["target_request_id"]
                active = self.active.get(target)
                self.event(request_id, "cancel_ack", target_request_id=target, accepted=active is not None)
                if active is not None:
                    active.set()
                    self.finish(target, "cancelled", code="cancelled", message="Answer cancelled.")
            elif kind == "shutdown":
                for active_id, cancel in list(self.active.items()):
                    cancel.set()
                    self.finish(active_id, "cancelled", code="shutdown", message="Assistant stopped.")
                self.event(request_id, "shutdown_ack")
                self.stopping = True

    def run(self,request_id: str,message: dict[str,Any],cancel: threading.Event)->None:
        external = False

        def progress(stage):
            nonlocal external
            if stage in {"planning", "cloud"}:
                external = True
            self.event(request_id, "progress", stage=stage)

        try:
            transport = getattr(self.provider, "transport", None)
            if isinstance(transport, CancellableJsonTransport):
                transport.bind_turn(cancel)
            inputs = (message["prompt"], message["contexts"], message["memories"])
            options = message.get("options")
            metadata = {}
            if options is not None:
                mode = ("hybrid" if isinstance(self.provider, HybridAssistantProvider) else
                        "cloud" if isinstance(self.provider, ResponsesAssistantProvider) else "local")
                route = choose_route(mode, *inputs, options)
                reason = route.reason
                if route.provider == "blocked":
                    raise AssistantProviderError("private_cloud_turn")
                if isinstance(self.provider, HybridAssistantProvider):
                    if route.provider == "hybrid":
                        try:
                            result = self.provider.complete(*inputs, cancel=cancel, options=options,
                                                            progress=progress)
                        except (AssistantProviderError, OSError, ValueError) as exc:
                            if cancel.is_set():
                                return
                            # Calling an unavailable worker again cannot fix its readiness.
                            if not external or str(exc) in {"worker_identity", "worker_unavailable"}:
                                raise
                            reason = "hybrid_failed"
                            progress("fallback")
                            result = self.provider.worker.complete(*inputs, options=options)
                    else:
                        if self.provider.wait_ready:
                            self.provider.wait_ready(cancel)
                        if cancel.is_set():
                            return
                        result = self.provider.worker.complete(*inputs, options=options)
                elif isinstance(self.provider, ResponsesAssistantProvider):
                    progress("cloud")
                    result = self.provider.complete(*inputs)
                else:
                    ready = getattr(transport, "wait_ready", None)
                    if ready:
                        ready(cancel)
                    if cancel.is_set():
                        return
                    result = self.provider.complete(*inputs, options=options)
                if bool(result.citations) != (options["intent"] == "library"):
                    raise AssistantProviderError("invalid_worker_evidence")
                metadata = {"route_reason": reason, "external_attempt": external,
                            "complexity": route.complexity, "input_bytes": result.input_bytes,
                            "max_output_tokens": result.max_output_tokens,
                            "history_pairs_trimmed": result.history_pairs_trimmed}
            elif isinstance(self.provider, HybridAssistantProvider):
                if inputs[1] or inputs[2]:
                    if self.provider.wait_ready:
                        self.provider.wait_ready(cancel)
                    if cancel.is_set():
                        return
                    result = self.provider.worker.complete(*inputs)
                else:
                    raise AssistantProviderError("invalid_worker_evidence")
            else:
                if isinstance(self.provider, ResponsesAssistantProvider) and (
                        sensitive(inputs[0]) or len(inputs[0]) > 2048):
                    raise AssistantProviderError("private_cloud_turn")
                if isinstance(self.provider, LocalAssistantProvider):
                    ready = getattr(self.provider.transport, "wait_ready", None)
                    if ready:
                        ready(cancel)
                result = self.provider.complete(*inputs)
            terminal = self.frame(
                request_id, "success", answer=result.answer,
                citations=[{"excerpt_id": item} for item in result.citations],
                provider=result.provider, model=result.model,
                **metadata,
            )
            # Check both escaped wire length and Qt's UTF-16 bound before the
            # first chunk. The preflighted bytes are the exact terminal frame.
            validate_answer(result.answer)
            for sequence, start in enumerate(range(0, len(result.answer), 512), 1):
                with self.lock:
                    if self.active.get(request_id) is not cancel or cancel.is_set():
                        return
                    self.event(request_id, "chunk", sequence=sequence, text=result.answer[start:start+512])
            self.finish(request_id, "success", token=cancel, encoded=terminal)
        except (AssistantProviderError, AssistantProtocolError) as exc:
            messages = {
                "answer_too_large": "The answer is too large. Ask for a shorter response.",
                "invalid_answer": "The provider returned an invalid answer. Try again.",
                "provider_unavailable": "The provider is unavailable. Check your provider settings.",
                "provider_timeout": "The provider did not respond within the time limit.",
                "provider_denied": "The provider denied access. Check your credentials and model access.",
                "rate_limited": "The provider is rate limiting requests. Try again later.",
                "worker_identity": "The local server is running a different model. Reconnect Qwen.",
                "missing_citations": "Qwen did not cite any supplied sources. Ask a narrower question.",
                "private_cloud_turn": "Use Qwen for this request. Its private context stays on this PC.",
                "context_budget_exceeded": "The model context is full. Try a shorter question or a narrower source.",
                "worker_unavailable": "Qwen did not become ready. Check local model setup.",
                "planner_unavailable": "Astra is unavailable. Check Codex sign-in and account access.",
                "chatgpt_login_required": "Sign in to ChatGPT in Codex before using Hybrid.",
                "review_rejected": "Astra could not approve the revised draft.",
                "private_source_in_draft": "The local draft copied a source or memory. Review stopped before sharing.",
                "invalid_worker_evidence": "Qwen did not supply a valid local citation.",
            }
            code = str(exc)
            if isinstance(exc, AssistantProtocolError):
                code = "answer_too_large" if code == "frame_too_large" else "invalid_answer"
            self.finish(request_id, "failure", token=cancel,
                        code=code if code in messages else "provider_failed",
                        external_attempt=external,
                        message=messages.get(code, "The configured assistant provider failed."))
        except Exception:
            self.finish(request_id, "failure", token=cancel, code="provider_failed",
                        external_attempt=external,
                        message="The configured assistant provider failed.")
        finally:
            # Covers early returns from transports and cancellation races.
            self.finish(request_id, "cancelled", token=cancel, code="cancelled",
                        message="Assistant answer cancelled.")

    def drain(self):
        with self.lock:
            self.stopping = True
            for cancel in self.active.values():
                cancel.set()
            workers = list(self.workers)
        deadline = time.monotonic() + 1
        for worker in workers:
            worker.join(max(0, deadline - time.monotonic()))


def main(argv=None)->int:
    parser=argparse.ArgumentParser(description="ELLA configured assistant endpoint")
    parser.add_argument("--provider",choices=("local","cloud","hybrid"),required=True);parser.add_argument("--model",required=True);parser.add_argument("--base-url")
    args=parser.parse_args(argv);transport=CancellableJsonTransport()
    if args.provider == "hybrid" or (args.provider == "local" and os.environ.get("ELLA_WORKER_TOKEN")):
        from .astra_planner import AstraPlanner
        from .managed_qwen import QwenTransport, WORKER_MODEL

        token = os.environ.pop("ELLA_WORKER_TOKEN", "")
        if not args.base_url or args.model != WORKER_MODEL or not token:
            parser.error("Hybrid requires a desktop-managed Qwen server")
        local = QwenTransport(args.base_url, token)
        worker = LocalAssistantProvider(args.base_url, args.model, local)
        if args.provider == "hybrid":
            provider = HybridAssistantProvider(AstraPlanner(), worker, wait_ready=local.wait_ready)
        else:
            provider = worker
    elif args.provider=="local":
        if not args.base_url:parser.error("--base-url is required for local provider")
        provider=LocalAssistantProvider(args.base_url,args.model,CancellableJsonTransport(loopback_only=True))
    else:
        if args.base_url:parser.error("--base-url is not accepted for cloud provider")
        key=os.environ.pop("ELLA_ASSISTANT_API_KEY","")
        if not key:parser.error("ELLA_ASSISTANT_API_KEY is required for cloud provider")
        provider=ResponsesAssistantProvider(args.model,key,transport)
    endpoint=AssistantEngine(provider)
    while frame := sys.stdin.buffer.readline(MAX_FRAME_BYTES + 1):
        request_id = "protocol"
        try:
            request = decode(frame)
            request_id = request["request_id"]
            endpoint.handle(request)
        except AssistantProtocolError as exc:
            endpoint.event(request_id, "failure", code=str(exc), message="Invalid assistant protocol message.")
            if str(exc) in ("invalid_frame", "version_mismatch"):
                endpoint.drain()
                return 2
        if endpoint.stopping:break
    endpoint.drain()
    return 0


if __name__=="__main__":raise SystemExit(main())
