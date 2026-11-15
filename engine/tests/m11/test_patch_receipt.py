"""Latest accepted patches can be compacted without dropping trusted results."""

from __future__ import annotations

import hashlib
import json
from uuid import uuid4

import pytest

from localforge.context.budget import canonical_json_bytes
from localforge.errors import WorkerLimitError
from localforge.models.protocol import MessageRole, ModelMessage
from localforge.tools import ToolResult
from tests.m10.test_token_limits import request_with_pairs, run_bound


def patch_request(*, tool='apply_patch', ok=True, current_hash='a' * 64):
    request = request_with_pairs()
    action = {'schema_version': 1, 'action': 'tool', 'name': tool, 'arguments': {
        'expected_source_hash': 'c' * 64,
        'edits': [{'path': 'src/app.py', 'operation': 'create', 'content': 'value = 42\n' * 160}],
    }}
    result = ToolResult(call_id=uuid4(), ok=ok, error_class=None if ok else 'patch_rejected',
        value={'changed_paths': ['src/app.py']}, duration_ms=0)
    exchange = (
        ModelMessage(role=MessageRole.ASSISTANT, content=json.dumps(action)),
        ModelMessage(role=MessageRole.USER, content='LOCALFORGE TRUSTED TOOL RESULT\n' +
            canonical_json_bytes({'current_source_hash': current_hash,
                                  'tool_result': result.model_dump(mode='json')}).decode()),
    )
    return request.model_copy(update={'messages': request.messages + exchange})


def test_over_budget_accepted_patch_uses_receipt_and_preserves_latest_verified_result():
    request = patch_request()
    original = request.model_dump_json()
    seen = []

    async def counter(messages):
        seen.append(messages)
        return sum(len(message.content) for message in messages)

    bounded = run_bound(request, counter, cap=1100)
    assert len(seen) == 2
    assert bounded.request.messages[:2] == request.messages[:2]
    assert bounded.request.messages[-1] == request.messages[-1]
    assert 'value = 42' not in bounded.request.messages[-2].content
    receipt = json.loads(bounded.request.messages[-2].content.split('\n', 1)[1])
    assert receipt['name'] == 'apply_patch'
    assert receipt['original_action_sha256'] == hashlib.sha256(request.messages[-2].content.encode()).hexdigest()
    assert bounded.omitted_history_hashes == (hashlib.sha256(canonical_json_bytes([
        message.model_dump(mode='json') for message in request.messages[-2:]
    ])).hexdigest(),)
    assert bounded.request.source_hash == request.source_hash
    assert bounded.request.context_hash == request.context_hash
    assert bounded.request.response_schema == request.response_schema
    assert bounded.request.max_output_tokens == request.max_output_tokens
    assert request.model_dump_json() == original


@pytest.mark.parametrize('changes', [
    {'ok': False}, {'current_hash': 'd' * 64}, {'tool': 'read_file'},
])
def test_failed_stale_or_unrecognized_actions_are_not_promoted_to_patch_receipts(changes):
    request = patch_request(**changes)

    async def counter(messages):
        return sum(len(message.content) for message in messages)

    with pytest.raises(WorkerLimitError, match='latest tool result'):
        run_bound(request, counter, cap=1100)


def test_small_accepted_patch_needs_no_compaction():
    request = patch_request()

    async def counter(messages):
        return 2000

    bounded = run_bound(request, counter)
    assert bounded.request.messages == request.messages and bounded.omitted_history_hashes == ()


def test_receipt_cannot_bypass_a_still_oversized_context_or_result():
    request = patch_request()
    seen = []

    async def counter(messages):
        seen.append(messages)
        return 3000

    with pytest.raises(WorkerLimitError, match='latest tool result'):
        run_bound(request, counter)
    assert len(seen) == 2
    assert seen[-1][-1] == request.messages[-1]
