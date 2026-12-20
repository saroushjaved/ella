import io
import json
import threading
import time

import pytest

from localforge.integration.assistant_engine import AssistantEngine
from localforge.integration.assistant_provider import AssistantProviderError, LocalAssistantProvider
from localforge.integration.hybrid_assistant import HybridAssistantProvider


CONTEXT = [{"id": "excerpt-1", "file_id": 1, "passage_ordinal": 0,
            "title": "Source", "text": "Private source", "sha256": "a" * 64}]
MEMORIES = [{"id": "memory-1", "category": "preference", "text": "Private memory"}]


class Planner:
    def __init__(self, *decisions):
        self.decisions = iter(decisions)
        self.reviews = []

    def plan(self, question, cancel):
        assert question == "Question"
        return "Find evidence"

    def review(self, question, draft, cancel):
        assert question == "Question"
        self.reviews.append(draft)
        return next(self.decisions)


class LoopbackFixture:
    def __init__(self):
        self.tasks = []
        self.citations = ["excerpt-1"]

    def post_json(self, url, **kwargs):
        assert url == "http://127.0.0.1:8080/v1/chat/completions"
        assert "Authorization" not in kwargs["headers"]
        data = json.loads(kwargs["document"]["messages"][1]["content"])
        self.payload = data
        self.tasks.append("Find evidence" if data["question"] == "Question" else json.loads(data["question"])["task"])
        answer = {"answer": f"Draft {len(self.tasks)}", "citations": self.citations}
        return {"model": "worker", "choices": [{"message": {"content": json.dumps(answer)}}]}


def make_provider(planner, transport):
    worker = LocalAssistantProvider("http://127.0.0.1:8080/v1", "worker", transport)
    return HybridAssistantProvider(planner, worker)


def chat(request_id):
    return {"protocol_version": 1, "request_id": request_id, "type": "chat",
            "prompt": "Question", "contexts": CONTEXT, "memories": MEMORIES}


def standalone_chat():
    return {**chat("chat-1"), "contexts": [], "memories": [], "options": {
        "intent": "chat", "route": "hybrid", "history": [],
        "style": {"tone": "warm", "length": "balanced", "language": "auto"},
    }}


def test_private_context_is_never_sent_to_planner():
    class ForbiddenPlanner:
        def plan(self, *args):
            pytest.fail("Private context was delegated")
        review = plan

    out = io.BytesIO()
    transport = LoopbackFixture()
    engine = AssistantEngine(make_provider(ForbiddenPlanner(), transport), out)
    request = standalone_chat()
    request.update(contexts=CONTEXT, memories=MEMORIES)
    request["options"]["intent"] = "library"
    engine.handle(request)
    deadline = time.monotonic() + 2
    while engine.active and time.monotonic() < deadline:
        time.sleep(.01)
    terminal = json.loads(out.getvalue().splitlines()[-1])
    assert terminal["provider"] == "local" and terminal["external_attempt"] is False
    assert terminal["route_reason"] == "private_context"
    assert transport.payload["excerpts"] == CONTEXT
    assert transport.payload["approved_memories"] == MEMORIES


def test_only_reviewed_draft_reaches_desktop():
    transport = LoopbackFixture()
    planner = Planner({"accept": False, "correction": "Clarify"}, {"accept": True})
    out = io.BytesIO()
    engine = AssistantEngine(make_provider(planner, transport), out)
    transport.citations = []
    engine.handle(standalone_chat())
    deadline = time.monotonic() + 2
    while engine.active and time.monotonic() < deadline:
        time.sleep(0.01)
    frames = list(map(json.loads, out.getvalue().splitlines()))
    assert [item["stage"] for item in frames if item["type"] == "progress"] == [
        "preparing", "planning", "drafting", "reviewing", "revising", "reviewing"]
    frames = [item for item in frames if item["type"] != "progress"]
    assert [item["type"] for item in frames] == ["accepted", "chunk", "success"]
    assert frames[1]["text"] == frames[2]["answer"] == "Draft 2"
    assert frames[2]["citations"] == []
    assert frames[2]["external_attempt"]
    assert frames[2]["provider"] == "hybrid"
    assert transport.tasks == ["Find evidence", "Clarify"]
    assert planner.reviews == ["Draft 1", "Draft 2"]


@pytest.mark.parametrize("decision, calls", [
    ({"accept": "yes"}, 1), ({"accept": True, "tool": "execute"}, 1),
    ({"accept": False, "correction": ""}, 1),
    ({"accept": False, "correction": "Retry"}, 2),
])
def test_unapproved_output_fails_closed(decision, calls):
    transport = LoopbackFixture()
    provider = make_provider(Planner(decision, decision), transport)
    with pytest.raises(AssistantProviderError):
        provider.complete("Question", CONTEXT, MEMORIES, cancel=threading.Event())
    assert len(transport.tasks) == calls


@pytest.mark.parametrize("citations", [[], ["unknown"], ["excerpt-1", "excerpt-1"]])
def test_bad_evidence_never_reaches_review(citations):
    planner = Planner({"accept": True})
    transport = LoopbackFixture()
    transport.citations = citations
    with pytest.raises(AssistantProviderError):
        make_provider(planner, transport).complete("Question", CONTEXT, MEMORIES, cancel=threading.Event())
    assert not planner.reviews


def test_cancellation_during_review_prevents_retry_and_late_success():
    started = threading.Event()
    stopped = threading.Event()

    class WaitingPlanner(Planner):
        def review(self, question, draft, cancel):
            started.set()
            assert cancel.wait(2)
            stopped.set()
            return {"accept": False, "correction": "Retry"}

    out = io.BytesIO()
    transport = LoopbackFixture()
    engine = AssistantEngine(make_provider(WaitingPlanner(), transport), out)
    transport.citations = []
    engine.handle(standalone_chat())
    assert started.wait(2)
    engine.handle({"protocol_version": 1, "request_id": "cancel-1",
                   "type": "cancel", "target_request_id": "chat-1"})
    assert stopped.wait(2)
    assert not engine.active
    assert transport.tasks == ["Find evidence"]
    assert [json.loads(frame)["type"] for frame in out.getvalue().splitlines()] == [
        "accepted", "progress", "progress", "progress", "progress", "cancel_ack", "cancelled"]


def test_astra_input_contains_only_question_and_local_draft(monkeypatch):
    from localforge.integration.astra_planner import AstraPlanner

    sent = []

    def capture(self, data, cancel):
        sent.append(data)
        if "draft" in data:
            return {"accept": True, "correction": ""}
        return {"instruction": "Summarize locally"}

    monkeypatch.setattr(AstraPlanner, "_ask", capture)
    planner = object.__new__(AstraPlanner)
    provider = make_provider(planner, LoopbackFixture())
    provider.complete("Question", CONTEXT, MEMORIES, cancel=threading.Event())
    assert sent == [{"question": "Question"}, {"question": "Question", "draft": "Draft 1"}]


@pytest.mark.parametrize("private", ["Private source", "Private memory"])
def test_copied_records_stop_before_review(private):
    class QuotingFixture(LoopbackFixture):
        def post_json(self, url, **kwargs):
            response = super().post_json(url, **kwargs)
            response["choices"][0]["message"]["content"] = json.dumps(
                {"answer": f"Here is the text: {private}", "citations": ["excerpt-1"]})
            return response

    planner = Planner({"accept": True})
    with pytest.raises(AssistantProviderError, match="private_source_in_draft"):
        make_provider(planner, QuotingFixture()).complete(
            "Question", CONTEXT, MEMORIES, cancel=threading.Event())
    assert planner.reviews == []


def test_managed_worker_rejects_nonlocal_or_changed_destination():
    from localforge.integration.managed_qwen import QwenTransport

    with pytest.raises(AssistantProviderError):
        QwenTransport("https://example.org/v1", "test")
    local = QwenTransport("http://127.0.0.1:8080/v1", "test")
    with pytest.raises(AssistantProviderError, match="invalid_worker_endpoint"):
        local.post_json("http://127.0.0.1:8081/v1/chat/completions", headers={}, document={})


def test_planner_does_not_fall_back_to_a_key(monkeypatch):
    import subprocess
    from localforge.integration import astra_planner

    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-only")
    monkeypatch.setenv("ELLA_WORKER_TOKEN", "synthetic-only")
    monkeypatch.setattr(astra_planner.shutil, "which", lambda _: "codex.exe")
    calls = []

    def logged_out(command, **kwargs):
        calls.append(command)
        assert "OPENAI_API_KEY" not in kwargs["env"]
        assert "ELLA_WORKER_TOKEN" not in kwargs["env"]
        return subprocess.CompletedProcess(command, 0, b"Logged in using an API key", b"")

    monkeypatch.setattr(astra_planner.subprocess, "run", logged_out)
    with pytest.raises(AssistantProviderError, match="chatgpt_login_required"):
        astra_planner.AstraPlanner().plan("Question", threading.Event())
    assert calls == [["codex.exe", "login", "status"]]


def test_planner_disables_active_connectors_only(monkeypatch):
    import subprocess
    from localforge.integration import astra_planner

    def listing(command, **kwargs):
        assert command[1:] == ["mcp", "list", "--json", "--disable", "plugins", "--disable", "apps"]
        data = [{"name": "existing", "enabled": True}, {"name": "inactive", "enabled": False}]
        return subprocess.CompletedProcess(command, 0, json.dumps(data).encode(), b"")

    monkeypatch.setattr(astra_planner.shutil, "which", lambda _: "codex.exe")
    monkeypatch.setattr(astra_planner.subprocess, "run", listing)
    assert astra_planner.AstraPlanner()._disable_connectors({}) == [
        "-c", "mcp_servers.existing.enabled=false"]


def test_cancelling_managed_generation_drains_transport(monkeypatch):
    import asyncio
    from localforge.integration.managed_qwen import QwenTransport, AsyncHttpJsonTransport

    cancel = threading.Event()
    closed = threading.Event()

    async def stalled(*args, **kwargs):
        try:
            cancel.set()
            await asyncio.sleep(20)
        finally:
            closed.set()

    monkeypatch.setattr(AsyncHttpJsonTransport, "post_json", stalled)
    transport = QwenTransport("http://127.0.0.1:8080/v1", "test")
    transport.turn.cancel = cancel
    with pytest.raises(AssistantProviderError, match="cancelled"):
        transport.post_json(transport.url + "/chat/completions", headers={},
                            document={"messages": [{"content": "Test"}, {"content": json.dumps({"excerpts": CONTEXT})}]},
                            timeout_seconds=2, max_response_bytes=1024)
    assert closed.is_set()


def test_managed_qwen_constrains_citations_to_the_current_excerpts(monkeypatch):
    from localforge.integration.managed_qwen import QwenTransport

    async def inspect_request(self, url, headers, document, **kwargs):
        citations = document["response_format"]["schema"]["properties"]["citations"]
        assert citations["minItems"] == 1
        assert citations["items"]["enum"] == ["excerpt-1"]
        assert headers["Authorization"] == "Bearer synthetic"
        return {}

    monkeypatch.setattr(QwenTransport, "_generate", inspect_request)
    transport = QwenTransport("http://127.0.0.1:8080/v1", "synthetic")
    transport.post_json(transport.url + "/chat/completions", headers={},
                        document={"messages": [{"content": "Test"},
                                               {"content": json.dumps({"excerpts": CONTEXT})}]})


def test_a_failed_planner_falls_back_once_without_review():
    class FailedPlanner:
        def plan(self, question, cancel):
            raise AssistantProviderError("planner_unavailable")

        def review(self, *args):
            pytest.fail("A failed planner must not review a fallback")

    transport = LoopbackFixture()
    transport.citations = []
    out = io.BytesIO()
    engine = AssistantEngine(make_provider(FailedPlanner(), transport), out)
    engine.handle(standalone_chat())
    deadline = time.monotonic() + 2
    while engine.active and time.monotonic() < deadline:
        time.sleep(.01)
    results = [json.loads(frame) for frame in out.getvalue().splitlines()]
    assert results[-1]["provider"] == "local"
    assert results[-1]["route_reason"] == "hybrid_failed"
    assert results[-1]["external_attempt"] is True
    assert len(transport.tasks) == 1


@pytest.mark.parametrize("prompt,selection,expected", [
    ("Hello", "auto", "local"),
    ("Review an architecture", "auto", "hybrid"),
    ("Review an architecture", "local", "local"),
    ("Hello", "hybrid", "hybrid"),
    ("Review our attached report", "hybrid", "local"),
    ("Analyze /home/example/app", "auto", "local"),
    ("Review x@example.org", "hybrid", "local"),
    ("Review my confidential draft", "auto", "local"),
    ("Review p\u200bassword", "hybrid", "local"),
    ("Review this file C:\\Work\\file", "auto", "local"),
])
def test_capability_policy(prompt, selection, expected):
    from localforge.integration.assistant_routing import choose_route
    options = standalone_chat()["options"]
    options["route"] = selection
    assert choose_route("hybrid", prompt, [], [], options).provider == expected
    assert choose_route("local", prompt, [], [], options).provider == "local"
    if expected == "local" and prompt != "Hello":
        assert choose_route("cloud", prompt, [], [], options).provider == "blocked"


def test_history_trimmed_in_pairs_and_still_private():
    from localforge.integration.assistant_provider import RESERVE_TOKENS, WINDOW_TOKENS
    request = standalone_chat()
    request["options"]["history"] = [{"role": "user", "text": "案" * 5000},
                                      {"role": "assistant", "text": "案" * 5000},
                                      {"role": "user", "text": "Recent"},
                                      {"role": "assistant", "text": "OK"}]
    request["options"]["style"]["length"] = "short"
    transport = LoopbackFixture()
    transport.citations = []
    engine = AssistantEngine(make_provider(Planner(), transport), io.BytesIO())
    engine.handle(request)
    deadline = time.monotonic() + 2
    while engine.active and time.monotonic() < deadline:
        time.sleep(.01)
    terminal = json.loads(engine.out.getvalue().splitlines()[-1])
    assert terminal["provider"] == "local"
    assert terminal["external_attempt"] is False
    assert terminal["history_pairs_trimmed"] == 1
    assert terminal["input_bytes"] + terminal["max_output_tokens"] + RESERVE_TOKENS <= WINDOW_TOKENS
    assert terminal["max_output_tokens"] == 1024
    assert transport.payload["conversation"] == request["options"]["history"][2:]


def test_large_evidence_fails_instead_of_dropping_or_forwarding_sources():
    request = standalone_chat()
    request["options"]["intent"] = "library"
    request["contexts"] = [{**CONTEXT[0], "text": "案" * 4096}]
    transport = LoopbackFixture()
    engine = AssistantEngine(make_provider(Planner(), transport), io.BytesIO())
    engine.handle(request)
    deadline = time.monotonic() + 2
    while engine.active and time.monotonic() < deadline:
        time.sleep(.01)
    terminal = json.loads(engine.out.getvalue().splitlines()[-1])
    assert terminal["code"] == "context_budget_exceeded"
    assert terminal["external_attempt"] is False
    assert not transport.tasks


def test_unavailable_worker_has_no_external_attempt_and_no_fallback_call():
    def offline(cancel):
        raise AssistantProviderError("worker_unavailable")

    transport = LoopbackFixture()
    provider = make_provider(Planner(), transport)
    provider.wait_ready = offline
    engine = AssistantEngine(provider, io.BytesIO())
    engine.handle(standalone_chat())
    deadline = time.monotonic() + 2
    while engine.active and time.monotonic() < deadline:
        time.sleep(.01)
    terminal = json.loads(engine.out.getvalue().splitlines()[-1])
    assert terminal["code"] == "worker_unavailable"
    assert terminal["external_attempt"] is False
    assert not transport.tasks


def test_missing_cli_still_allows_local_fallback(monkeypatch):
    from localforge.integration import astra_planner

    monkeypatch.setattr(astra_planner.shutil, "which", lambda _: None)
    monkeypatch.setattr(astra_planner.Path, "is_file", lambda _: False)
    transport = LoopbackFixture()
    transport.citations = []
    engine = AssistantEngine(make_provider(astra_planner.AstraPlanner(), transport), io.BytesIO())
    engine.handle(standalone_chat())
    deadline = time.monotonic() + 2
    while engine.active and time.monotonic() < deadline:
        time.sleep(.01)
    terminal = json.loads(engine.out.getvalue().splitlines()[-1])
    assert terminal["route_reason"] == "hybrid_failed"
    assert terminal["provider"] == "local"
    assert len(transport.tasks) == 1
