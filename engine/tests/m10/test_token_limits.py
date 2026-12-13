from __future__ import annotations

import asyncio
import hashlib
from uuid import uuid4

import pytest

from localforge.conductor.token_limits import MAX_LOCAL_FRAME_BYTES, bound_local_request
from localforge.context.budget import canonical_json_bytes
from localforge.errors import (
    InferenceCancelledError,
    ProviderProtocolError,
    ProviderTimeoutError,
    WorkerLimitError,
)
from localforge.models.protocol import (
    CancellationToken,
    MessageRole,
    ModelMessage,
    ModelRequest,
    ModelRole,
)


def request_with_pairs(pair_count=0, *, timeout=1.0):
    messages = [ModelMessage(role=MessageRole.SYSTEM, content="TRUSTED POLICY"),
                ModelMessage(role=MessageRole.USER, content="SOURCE CONTEXT")]
    for index in range(pair_count):
        messages.extend((
            ModelMessage(role=MessageRole.ASSISTANT, content=f"tool action {index}"),
            ModelMessage(role=MessageRole.USER, content=f"TRUSTED RESULT {index} current_source_hash latest-{index}"),
        ))
    return ModelRequest(
        call_id=uuid4(), operation_id=uuid4(), session_id=uuid4(), attempt_id=uuid4(),
        role=ModelRole.WORKER, provider="llama_cpp", model="qualified-qwen",
        source_hash="a" * 64, context_hash="b" * 64, prompt_version="worker-v3",
        messages=tuple(messages), response_schema={"type": "object"},
        estimated_input_tokens=20_000, max_input_tokens=100_000,
        max_output_tokens=1024, timeout_seconds=timeout,
    )


def run_bound(request, counter, *, cap=2816, cancel=None):
    return asyncio.run(bound_local_request(request, cap, counter, cancel or CancellationToken()))


def test_exact_token_count_replaces_byte_estimate_without_mutating_request():
    request = request_with_pairs(2)
    original = request.model_dump_json()
    seen = []

    async def counter(messages):
        seen.append(messages)
        return 1964

    bounded = run_bound(request, counter)
    assert bounded.omitted_history_hashes == ()
    assert bounded.request.messages == request.messages
    assert bounded.request.estimated_input_tokens == 1964
    assert bounded.request.max_input_tokens == 2816
    assert bounded.request.max_output_tokens == request.max_output_tokens
    assert bounded.request.source_hash == request.source_hash
    assert bounded.request.context_hash == request.context_hash
    assert request.model_dump_json() == original
    assert seen == [request.messages]


def test_omits_only_oldest_whole_pairs_and_preserves_latest_source_hash():
    request = request_with_pairs(3)
    seen = []

    async def counter(messages):
        seen.append(messages)
        return 700 * len(messages)

    bounded = run_bound(request, counter)
    assert [len(messages) for messages in seen] == [8, 6, 4]
    assert bounded.request.messages == request.messages[:2] + request.messages[-2:]
    assert "latest-2" in bounded.request.messages[-1].content
    assert bounded.request.estimated_input_tokens == 2800
    hashes = tuple(hashlib.sha256(canonical_json_bytes([
        message.model_dump(mode="json") for message in request.messages[index:index + 2]
    ])).hexdigest() for index in (2, 4))
    assert bounded.omitted_history_hashes == hashes


@pytest.mark.parametrize("pairs", [0, 1, 4])
def test_immutable_context_or_latest_pair_too_large_refuses(pairs):
    request = request_with_pairs(pairs)
    seen = []

    async def counter(messages):
        seen.append(messages)
        return 3000

    with pytest.raises(WorkerLimitError, match="latest tool result"):
        run_bound(request, counter)
    assert len(seen[-1]) <= 4
    assert seen[-1][:2] == request.messages[:2]
    if pairs:
        assert seen[-1][-2:] == request.messages[-2:]


@pytest.mark.parametrize("messages", [
    (ModelMessage(role=MessageRole.SYSTEM, content="policy"), ModelMessage(role=MessageRole.ASSISTANT, content="wrong context")),
    (ModelMessage(role=MessageRole.SYSTEM, content="policy"), ModelMessage(role=MessageRole.USER, content="context"),
     ModelMessage(role=MessageRole.ASSISTANT, content="unfinished")),
    (ModelMessage(role=MessageRole.SYSTEM, content="policy"), ModelMessage(role=MessageRole.USER, content="context"),
     ModelMessage(role=MessageRole.USER, content="wrong pair"), ModelMessage(role=MessageRole.ASSISTANT, content="wrong pair")),
])
def test_invalid_history_roles_are_never_trimmed_or_counted(messages):
    request = request_with_pairs().model_copy(update={"messages": messages})

    async def counter(messages):
        pytest.fail("invalid history must not reach tokenizer")

    with pytest.raises(ProviderProtocolError, match="history"):
        run_bound(request, counter)


@pytest.mark.parametrize("count", [True, False, -1, 0, 1_000_000, 1_000_001, 1.0, "10", None])
def test_malformed_token_count_fails_closed(count):
    async def counter(messages):
        return count

    with pytest.raises(ProviderProtocolError, match="invalid token count"):
        run_bound(request_with_pairs(), counter)


def test_counter_exception_is_a_safe_protocol_failure():
    async def counter(messages):
        raise RuntimeError("private provider diagnostics")

    with pytest.raises(ProviderProtocolError) as caught:
        run_bound(request_with_pairs(), counter)
    assert "private provider" not in str(caught.value)


def test_malformed_repeated_count_after_one_omission_fails_closed():
    calls = []

    async def counter(messages):
        calls.append(messages)
        return 3000 if len(calls) == 1 else True

    with pytest.raises(ProviderProtocolError):
        run_bound(request_with_pairs(3), counter)
    assert [len(item) for item in calls] == [8, 6]


def test_precancelled_request_never_calls_tokenizer():
    cancel = CancellationToken()
    cancel.cancel("stopped")

    async def counter(messages):
        pytest.fail("cancelled request must not count")

    with pytest.raises(InferenceCancelledError, match="stopped"):
        run_bound(request_with_pairs(), counter, cancel=cancel)


def test_cancellation_interrupts_tokenizer_and_drains_it():
    async def exercise():
        cancel = CancellationToken()
        started = asyncio.Event()
        finished = asyncio.Event()

        async def counter(messages):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                finished.set()

        task = asyncio.create_task(bound_local_request(request_with_pairs(), 2816, counter, cancel))
        await started.wait()
        cancel.cancel("pause")
        with pytest.raises(InferenceCancelledError, match="pause"):
            await task
        assert finished.is_set()

    asyncio.run(exercise())


def test_tokenizer_deadline_times_out_and_drains():
    finished = []

    async def counter(messages):
        try:
            await asyncio.Event().wait()
        finally:
            finished.append(True)

    with pytest.raises(ProviderTimeoutError):
        run_bound(request_with_pairs(timeout=0.01), counter)
    assert finished == [True]


def test_history_turn_limit_refuses_before_count():
    async def counter(messages):
        pytest.fail("excessive history must not reach tokenizer")

    with pytest.raises(WorkerLimitError, match="history turn"):
        run_bound(request_with_pairs(32), counter)


def test_frame_byte_limit_refuses_before_count():
    request = request_with_pairs().model_copy(update={"messages": (
        ModelMessage(role=MessageRole.SYSTEM, content="x" * MAX_LOCAL_FRAME_BYTES),
        ModelMessage(role=MessageRole.USER, content="source"),
    )})

    async def counter(messages):
        pytest.fail("oversized frame must not reach tokenizer")

    with pytest.raises(WorkerLimitError, match="frame byte"):
        run_bound(request, counter)
