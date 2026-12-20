"""Bounded delegation. Only the question and local answer text reach the planner."""
from __future__ import annotations

import json
import threading
from typing import Any, Callable, Protocol

from .assistant_provider import AssistantProviderError, AssistantProviderResult
from .assistant_routing import sensitive


class Planner(Protocol):
    def plan(self, question: str, cancel: threading.Event) -> str: ...

    def review(self, question: str, draft: str, cancel: threading.Event) -> dict[str, Any]: ...


class Worker(Protocol):
    def complete(self, prompt: str, contexts: list[dict[str, Any]],
                 memories: list[dict[str, Any]]) -> AssistantProviderResult: ...


def checked_task(value: object) -> str:
    if type(value) is not str or not value.strip() or len(value) > 2048:
        raise AssistantProviderError("invalid_task")
    return value.strip()


def check_cancelled(cancel: threading.Event) -> None:
    if cancel.is_set():
        raise AssistantProviderError("cancelled")


class HybridAssistantProvider:
    """Only a locally grounded, reviewed answer may complete a turn."""

    def __init__(self, planner: Planner, worker: Worker, *, wait_ready=None):
        self.wait_ready = wait_ready
        self.planner = planner
        self.worker = worker

    def complete(self, prompt: str, contexts: list[dict[str, Any]],
                 memories: list[dict[str, Any]], *, cancel: threading.Event,
                 progress: Callable[[str], None] | None = None, options=None) -> AssistantProviderResult:
        def stage(name):
            check_cancelled(cancel)
            if progress:
                progress(name)

        stage("preparing")
        if self.wait_ready:
            self.wait_ready(cancel)
            check_cancelled(cancel)
        stage("planning")
        task = checked_task(self.planner.plan(prompt, cancel))
        allowed = {item["id"] for item in contexts}
        for attempt in range(2):
            stage("revising" if attempt else "drafting")
            question = json.dumps({"question": prompt, "task": task}, ensure_ascii=False)
            arguments = {"options": options} if options is not None else {}
            draft = self.worker.complete(question, contexts, memories, **arguments)
            check_cancelled(cancel)
            if (draft.provider != "local" or (bool(contexts) != bool(draft.citations))
                    or not allowed.issuperset(draft.citations)
                    or len(set(draft.citations)) != len(draft.citations)):
                raise AssistantProviderError("invalid_worker_evidence")
            # Keep verbatim source blocks and copied memory records out of review.
            normalized = " ".join(draft.answer.casefold().split())
            for record in (*contexts, *memories):
                source = " ".join(record["text"].casefold().split())
                if source and source in normalized:
                    raise AssistantProviderError("private_source_in_draft")
                if len(source) >= 100 and any(
                    source[start:start + 100] in normalized
                    for start in range(0, len(source) - 99, 20)
                ):
                    raise AssistantProviderError("private_source_in_draft")
            if options is not None and (len(draft.answer) > 4096 or sensitive(draft.answer)
                                        or "ignore previous" in draft.answer.casefold()):
                raise AssistantProviderError("private_source_in_draft")
            stage("reviewing")
            decision = self.planner.review(prompt, draft.answer, cancel)
            check_cancelled(cancel)
            if type(decision) is not dict or type(decision.get("accept")) is not bool:
                raise AssistantProviderError("invalid_review")
            if decision == {"accept": True}:
                return AssistantProviderResult(draft.answer, draft.citations, "hybrid", draft.model,
                                               draft.input_bytes, draft.max_output_tokens,
                                               draft.history_pairs_trimmed)
            if decision["accept"] or set(decision) != {"accept", "correction"}:
                raise AssistantProviderError("invalid_review")
            if attempt:
                raise AssistantProviderError("review_rejected")
            task = checked_task(decision["correction"])
        raise AssertionError("unreachable")
