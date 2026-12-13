"""Configured assistant endpoint; the desktop remains retrieval and persistence authority."""
from __future__ import annotations

import argparse
import os
import re
import sys
import threading
from typing import Any, Protocol

from .assistant_protocol import AssistantProtocolError, PROTOCOL_VERSION, decode, encode, validate_request
from .hybrid_assistant import HybridAssistantProvider
from .assistant_provider import (AssistantProviderError, AssistantProviderResult, LocalAssistantProvider,
                                 ResponsesAssistantProvider, UrllibJsonTransport)


class Provider(Protocol):
    def complete(self,prompt: str,contexts: list[dict[str,Any]],memories: list[dict[str,Any]])->AssistantProviderResult: ...


PERSONAL = re.compile(
    r"(?i)\b(my|mine|remember|recall|earlier|previous|above|password|secret|token|private|confidential)\b"
    r"|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|[A-Za-z]:[\\/]|(?:sk|ghp)[_-][\w-]+"
)
COMPLEX = re.compile(r"(?i)\b(compare|design|review|trade-offs?|strategy|evaluate|plan)\b")


def remote_eligible(prompt, contexts, memories, options):
    return (len(prompt) <= 2048
            and options["style"] == {"tone": "warm", "length": "balanced", "language": "auto"}
            and not (contexts or memories or options["history"] or PERSONAL.search(prompt)))


class AssistantEngine:
    def __init__(self,provider: Provider | HybridAssistantProvider,out=None):
        self.provider,self.out=provider,out or sys.stdout.buffer
        self.lock,self.active,self.terminal=threading.RLock(),{},set();self.stopping=False

    def event(self,request_id: str,kind: str,**fields: Any)->None:
        with self.lock:
            if kind in ("chunk", "progress") and request_id not in self.active:
                return
            self.out.write(encode({"protocol_version":PROTOCOL_VERSION,"request_id":request_id,"type":kind,**fields}));self.out.flush()

    def finish(self,request_id: str,kind: str,**fields: Any)->None:
        with self.lock:
            if request_id in self.terminal:return
            self.terminal.add(request_id);self.out.write(encode({"protocol_version":PROTOCOL_VERSION,"request_id":request_id,"type":kind,**fields}));self.out.flush()
            self.active.pop(request_id,None)

    def handle(self,message: dict[str,Any])->None:
        validate_request(message);request_id,kind=message["request_id"],message["type"]
        if kind=="hello":self.event(request_id,"hello",simulation=False,capabilities=["streaming","cancellation","citations","assistant-turn-options"]);return
        with self.lock:
            if kind == "chat":
                if self.active or request_id in self.terminal:
                    self.event(request_id, "failure", code="busy", message="Request unavailable.")
                    return
                cancel = threading.Event()
                self.active[request_id] = cancel
                self.event(request_id, "accepted", sequence=0)
                threading.Thread(target=self.run, args=(request_id, message, cancel), daemon=True).start()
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
        try:
            inputs = (message["prompt"], message["contexts"], message["memories"])
            options = message.get("options")
            reason, external = "configured", False
            if options is not None:
                eligible = remote_eligible(*inputs, options)
                route = options["route"]
                if isinstance(self.provider, HybridAssistantProvider):
                    use_hybrid = eligible and (route == "hybrid" or (route == "auto" and COMPLEX.search(inputs[0])))
                    if use_hybrid:
                        external = True
                        try:
                            result = self.provider.complete(*inputs, cancel=cancel, options=options,
                                progress=lambda stage: self.event(request_id, "progress", stage=stage))
                        except (AssistantProviderError, OSError, ValueError):
                            if cancel.is_set():
                                return
                            reason = "hybrid_failed"
                            self.event(request_id, "progress", stage="fallback")
                            result = self.provider.worker.complete(*inputs, options=options)
                    else:
                        reason = "private_context" if not eligible else "local_route"
                        if self.provider.wait_ready:
                            self.provider.wait_ready(cancel)
                        if cancel.is_set():
                            return
                        result = self.provider.worker.complete(*inputs, options=options)
                elif isinstance(self.provider, ResponsesAssistantProvider):
                    if not eligible or route == "local":
                        raise AssistantProviderError("private_cloud_turn")
                    external = True
                    result = self.provider.complete(*inputs)
                else:
                    ready = getattr(self.provider.transport, "wait_ready", None)
                    if ready:
                        ready(cancel)
                    if cancel.is_set():
                        return
                    result = self.provider.complete(*inputs, options=options)
                if bool(result.citations) != (options["intent"] == "library"):
                    raise AssistantProviderError("invalid_worker_evidence")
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
                if isinstance(self.provider, ResponsesAssistantProvider) and PERSONAL.search(inputs[0]):
                    raise AssistantProviderError("private_cloud_turn")
                if isinstance(self.provider, LocalAssistantProvider):
                    ready = getattr(self.provider.transport, "wait_ready", None)
                    if ready:
                        ready(cancel)
                result = self.provider.complete(*inputs)
        except AssistantProviderError as exc:
            messages = {
                "private_cloud_turn": "Use Qwen for this request. Its private context stays on this PC.",
                "context_budget_exceeded": "The model context is full. Try a shorter question or a narrower source.",
                "worker_unavailable": "Qwen did not become ready. Check local model setup.",
                "planner_unavailable": "Astra is unavailable. Check Codex sign-in and account access.",
                "chatgpt_login_required": "Sign in to ChatGPT in Codex before using Hybrid.",
                "review_rejected": "Astra could not approve the revised draft.",
                "private_source_in_draft": "The local draft copied a source or memory. Review stopped before sharing.",
                "invalid_worker_evidence": "Qwen did not supply a valid local citation.",
            }
            self.finish(request_id, "failure", code="provider_failed",
                        message=messages.get(str(exc), "The configured assistant provider failed."))
            return
        except Exception:self.finish(request_id,"failure",code="provider_failed",message="The configured assistant provider failed.");return
        if cancel.is_set() or request_id in self.terminal:return
        for sequence,start in enumerate(range(0,len(result.answer),512),1):
            if cancel.is_set() or request_id in self.terminal:return
            self.event(request_id,"chunk",sequence=sequence,text=result.answer[start:start+512])
        self.finish(request_id,"success",answer=result.answer,citations=[{"excerpt_id":item} for item in result.citations],provider=result.provider,model=result.model, **({"route_reason": reason, "external_attempt": external} if options is not None else {}))


def main(argv=None)->int:
    parser=argparse.ArgumentParser(description="ELLA configured assistant endpoint")
    parser.add_argument("--provider",choices=("local","cloud","hybrid"),required=True);parser.add_argument("--model",required=True);parser.add_argument("--base-url")
    args=parser.parse_args(argv);transport=UrllibJsonTransport()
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
        provider=LocalAssistantProvider(args.base_url,args.model,UrllibJsonTransport(loopback_only=True))
    else:
        if args.base_url:parser.error("--base-url is not accepted for cloud provider")
        key=os.environ.pop("ELLA_ASSISTANT_API_KEY","")
        if not key:parser.error("ELLA_ASSISTANT_API_KEY is required for cloud provider")
        provider=ResponsesAssistantProvider(args.model,key,transport)
    endpoint=AssistantEngine(provider)
    for frame in sys.stdin.buffer:
        try:endpoint.handle(decode(frame))
        except AssistantProtocolError as exc:
            endpoint.event("protocol","failure",code=str(exc),message="Invalid assistant protocol message.")
            if str(exc)=="version_mismatch":return 2
        if endpoint.stopping:break
    return 0


if __name__=="__main__":raise SystemExit(main())
