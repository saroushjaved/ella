"""Configured assistant endpoint; the desktop remains retrieval and persistence authority."""
from __future__ import annotations

import argparse
import os
import sys
import threading
from typing import Any, Protocol

from .assistant_protocol import AssistantProtocolError, PROTOCOL_VERSION, decode, encode, validate_request
from .assistant_provider import (AssistantProviderError, AssistantProviderResult, LocalAssistantProvider,
                                 ResponsesAssistantProvider, UrllibJsonTransport)


class Provider(Protocol):
    def complete(self,prompt: str,contexts: list[dict[str,Any]],memories: list[dict[str,Any]])->AssistantProviderResult: ...


class AssistantEngine:
    def __init__(self,provider: Provider,out=None):
        self.provider,self.out=provider,out or sys.stdout.buffer
        self.lock,self.active,self.terminal=threading.Lock(),{},set();self.stopping=False

    def event(self,request_id: str,kind: str,**fields: Any)->None:
        with self.lock:self.out.write(encode({"protocol_version":PROTOCOL_VERSION,"request_id":request_id,"type":kind,**fields}));self.out.flush()

    def finish(self,request_id: str,kind: str,**fields: Any)->None:
        with self.lock:
            if request_id in self.terminal:return
            self.terminal.add(request_id);self.out.write(encode({"protocol_version":PROTOCOL_VERSION,"request_id":request_id,"type":kind,**fields}));self.out.flush()
        self.active.pop(request_id,None)

    def handle(self,message: dict[str,Any])->None:
        validate_request(message);request_id,kind=message["request_id"],message["type"]
        if kind=="hello":self.event(request_id,"hello",simulation=False,capabilities=["streaming","cancellation","citations"]);return
        if kind=="chat":
            if self.active:self.event(request_id,"failure",code="busy",message="An assistant answer is already active.");return
            cancel=threading.Event();self.active[request_id]=cancel;self.event(request_id,"accepted",sequence=0)
            threading.Thread(target=self.run,args=(request_id,message,cancel),daemon=True).start();return
        if kind=="cancel":
            target=message["target_request_id"];accepted=target in self.active and target not in self.terminal
            self.event(request_id,"cancel_ack",target_request_id=target,accepted=accepted)
            if accepted:self.active[target].set();self.finish(target,"cancelled",code="cancelled",message="Answer cancelled.")
            return
        if kind=="shutdown":
            shutdown_id=request_id
            for active_id,cancel in list(self.active.items()):cancel.set();self.finish(active_id,"cancelled",code="shutdown",message="Assistant stopped.")
            self.event(shutdown_id,"shutdown_ack");self.stopping=True

    def run(self,request_id: str,message: dict[str,Any],cancel: threading.Event)->None:
        try:result=self.provider.complete(message["prompt"],message["contexts"],message["memories"])
        except AssistantProviderError:self.finish(request_id,"failure",code="provider_failed",message="The configured assistant provider failed.");return
        except Exception:self.finish(request_id,"failure",code="provider_failed",message="The configured assistant provider failed.");return
        if cancel.is_set() or request_id in self.terminal:return
        for sequence,start in enumerate(range(0,len(result.answer),512),1):
            if cancel.is_set() or request_id in self.terminal:return
            self.event(request_id,"chunk",sequence=sequence,text=result.answer[start:start+512])
        self.finish(request_id,"success",answer=result.answer,citations=[{"excerpt_id":item} for item in result.citations],provider=result.provider,model=result.model)


def main(argv=None)->int:
    parser=argparse.ArgumentParser(description="ELLA configured assistant endpoint")
    parser.add_argument("--provider",choices=("local","cloud"),required=True);parser.add_argument("--model",required=True);parser.add_argument("--base-url")
    args=parser.parse_args(argv);transport=UrllibJsonTransport()
    if args.provider=="local":
        if not args.base_url:parser.error("--base-url is required for local provider")
        provider=LocalAssistantProvider(args.base_url,args.model,transport)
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
