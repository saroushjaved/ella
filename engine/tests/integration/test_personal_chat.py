"""Regressions from personal-assistant validation, with no live provider."""
import json

import pytest

from localforge.integration.assistant_provider import (
    LocalAssistantProvider, RESERVE_TOKENS, WINDOW_TOKENS, budgeted_messages,
)
from localforge.integration.managed_qwen import QwenTransport, WORKER_MODEL


def chat(*pairs):
    history = [dict(role=role, text=text) for pair in pairs
               for role, text in zip(("user", "assistant"), pair)]
    return {"intent": "chat", "history": history, "route": "local",
            "style": {"length": "short", "tone": "direct", "language": "auto"}}


def payload(prompt, *pairs):
    _, text, cost, output, _ = budgeted_messages(prompt, [], [], chat(*pairs))
    assert cost + output + RESERVE_TOKENS <= WINDOW_TOKENS
    return json.loads(text)


PLAN = ("I have 75 minutes. Allow 15 minutes for preparation and 22 for practice. "
        "How much time remains?", "I think 90 minutes.")
CHANGE = ("Change the practice portion to 35 minutes. How much time remains?", "40 minutes.")


def test_revised_amount_replaces_earlier_value_and_recomputes_from_user_inputs():
    data = payload(CHANGE[0], PLAN)
    assert data["calculation"]["remaining"] == 25
    assert data["calculation"]["steps"] == ["75 - 15 = 60", "60 - 35 = 25"]
    assert data["calculation"]["unit"] == "minutes"
    assert data["question"] == CHANGE[0]


def test_recheck_reconstructs_all_intermediate_values_from_persisted_history():
    data = payload("Check my calculation. Show each subtraction.", PLAN, CHANGE,
                   ("How much time is left?", "There are 400 minutes left."))
    assert data["calculation"]["steps"] == ["75 - 15 = 60", "60 - 35 = 25"]
    assert data["calculation"]["remaining"] == 25


def test_independent_subtraction_and_new_allocation_replace_stale_inputs():
    assert payload("Calculate 100 minus 28 minus 7.", PLAN)["calculation"]["remaining"] == 65
    assert payload("I have 8 hours. Reserve 3 hours for design and 2 for testing. "
                   "How many hours are left?", PLAN)["calculation"]["remaining"] == 3


@pytest.mark.parametrize("question", [
    "How many minutes remain for lunch if we have an extra 10 minutes?",
    "Change the practice portion to 2 hours. How much time remains?",
    "Change the rehearsal portion to 5 minutes. How much time remains?",
    "What is left in my account?",
    "Explain how to use a queue.",
    "Write an email with the calculation.",
    "Calculate 3 - 2 * 5.",
    "How many seconds are left?",
    "2026-12-20",
])
def test_unsupported_or_unrelated_requests_do_not_inherit_a_result(question):
    assert "calculation" not in payload(question, PLAN)


def test_order_and_bounded_arithmetic():
    data = payload("Subtract practice first, then preparation. Show the steps.", PLAN)
    assert data["calculation"]["steps"] == ["75 - 22 = 53", "53 - 15 = 38"]
    assert payload("Calculate 5 - 7")["calculation"]["remaining"] == -2
    assert "calculation" not in payload("1 - " * 100 + "2")


def test_no_use_of_trimmed_or_cross_chat_history():
    large = (PLAN[0], "案" * 5200)
    assert "calculation" not in payload(CHANGE[0], large)
    assert "calculation" not in payload(CHANGE[0])
    assert "calculation" not in payload("Show the calculation.", PLAN, ("Tell me a joke.", "OK"))


def request_to_qwen(monkeypatch, prompt, options, excerpts=None):
    captured = {}
    async def capture(self, url, headers, document, **kwargs):
        captured.update(document)
        cites = ["excerpt-1"] if excerpts else []
        content = json.dumps({"answer": "Synthetic response", "citations": cites})
        return {"model": WORKER_MODEL, "choices": [{"message": {"content": content}}]}

    monkeypatch.setattr(QwenTransport, "_generate", capture)
    endpoint = "http://127.0.0.1:8000/v1"
    provider = LocalAssistantProvider(endpoint, WORKER_MODEL, QwenTransport(endpoint, "fixture"))
    provider.complete(prompt, excerpts or [], [], options=options)
    return captured


def test_edit_keeps_prior_draft_as_data_without_grounding_instructions(monkeypatch):
    prior = "Bring a jacket on Tuesday."
    prompt = "Change it to Wednesday. Give me the revised sentence only."
    request = request_to_qwen(monkeypatch, prompt, chat(("Write a reminder.", prior)))
    system, user = request["messages"]
    assert "cite the excerpts" not in system["content"]
    assert "draft" in system["content"].lower()
    assert "approved_memories" in system["content"]
    assert request["response_format"]["schema"]["properties"]["answer"]["minLength"] == 1
    assert prior not in system["content"]
    assert json.loads(user["content"])["conversation"][-1]["text"] == prior
    assert json.loads(user["content"])["question"] == prompt
    assert request["response_format"]["schema"]["properties"]["citations"]["maxItems"] == 0


def test_grounded_turn_still_requires_evidence_and_excludes_chat_arithmetic(monkeypatch):
    options = {**chat(PLAN), "intent": "library"}
    request = request_to_qwen(monkeypatch, CHANGE[0], options, [{"id": "excerpt-1", "text": "Source"}])
    system, user = request["messages"]
    assert "cite the excerpts" in system["content"]
    assert "calculation" not in json.loads(user["content"])
    citations = request["response_format"]["schema"]["properties"]["citations"]
    assert citations["minItems"] == 1
    assert citations["items"]["enum"] == ["excerpt-1"]
