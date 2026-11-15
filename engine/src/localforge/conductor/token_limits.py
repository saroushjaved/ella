"""Deterministic local-tokenizer admission for the qualified runtime adapter."""

from __future__ import annotations

import hashlib
from collections.abc import Awaitable, Callable

from localforge.context.budget import canonical_json_bytes
from localforge.domain._base import SchemaModel, Sha256
from localforge.errors import (
    ActionValidationError,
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
    ToolAction,
    await_with_cancel,
    parse_worker_action,
    strict_json_document,
)
from localforge.tools import ApplyPatchArguments, ToolResult

MAX_LOCAL_FRAME_BYTES = 100 * 1024
MAX_LOCAL_TURNS = 32


class BoundLocalRequest(SchemaModel):
    request: ModelRequest
    # Each checksum identifies an omitted/replaced assistant/user exchange.
    omitted_history_hashes: tuple[Sha256, ...] = ()


def _patch_receipt(request, messages):
    """Replace only an accepted patch body; preserve its exact trusted result."""
    if request.role is not ModelRole.WORKER or len(messages) != 4:
        return None
    try:
        action = parse_worker_action(messages[-2].content)
        if not isinstance(action, ToolAction) or action.name != 'apply_patch':
            return None
        ApplyPatchArguments.model_validate_json(canonical_json_bytes(action.arguments))
        prefix = 'LOCALFORGE TRUSTED TOOL RESULT\n'
        if not messages[-1].content.startswith(prefix):
            return None
        result = strict_json_document(messages[-1].content[len(prefix):])
        if set(result) != {'current_source_hash', 'tool_result'} or result['current_source_hash'] != request.source_hash:
            return None
        if not ToolResult.model_validate_json(canonical_json_bytes(result['tool_result'])).ok:
            return None
    except (ActionValidationError, ValueError, TypeError, UnicodeError, RecursionError):
        return None
    receipt = canonical_json_bytes({'kind': 'compacted_prior_patch', 'name': 'apply_patch',
        'original_action_sha256': hashlib.sha256(messages[-2].content.encode('utf-8')).hexdigest(),
        'content_omitted': True}).decode('utf-8')
    return messages[:2] + (ModelMessage(role=MessageRole.ASSISTANT,
        content='LOCALFORGE COMPACTED PRIOR PATCH ACTION\n' + receipt), messages[-1])


async def bound_local_request(
    request: ModelRequest,
    max_input_tokens: int,
    token_counter: Callable[[tuple[ModelMessage, ...]], Awaitable[int]],
    cancel: CancellationToken,
) -> BoundLocalRequest:
    """Keep trusted input/results, dropping old pairs and oversized patch bodies.

    The callback uses the pinned local server's chat template and tokenizer.
    It performs no completion or model decision. One deadline bounds all
    recounts together, and neither source/context hashes nor output caps change.
    """

    cancel.raise_if_cancelled()
    if type(max_input_tokens) is not int or not 1 <= max_input_tokens <= 1_000_000:
        raise ValueError("local input token cap is outside policy")
    # Nested schema dictionaries are mutable despite frozen model contracts.
    # Make and validate an independent snapshot at the adapter boundary.
    try:
        request = ModelRequest.model_validate_json(request.model_dump_json())
    except ValueError as exc:
        raise ProviderProtocolError("local inference request is invalid") from exc
    messages = request.messages
    if len(messages) > 2 * MAX_LOCAL_TURNS:
        raise WorkerLimitError("local request exceeds its history turn limit")
    if len(canonical_json_bytes(request.model_dump(mode="json"))) > MAX_LOCAL_FRAME_BYTES:
        raise WorkerLimitError("local request exceeds its frame byte limit")
    if (len(messages) < 2 or messages[0].role is not MessageRole.SYSTEM
        or messages[1].role is not MessageRole.USER or len(messages) % 2):
        raise ProviderProtocolError("local request has an incomplete tool history")
    for index in range(2, len(messages), 2):
        if (
            messages[index].role is not MessageRole.ASSISTANT
            or messages[index + 1].role is not MessageRole.USER
        ):
            raise ProviderProtocolError("local request tool history roles are invalid")

    async def admit() -> BoundLocalRequest:
        current = messages
        omitted: list[str] = []
        while True:
            cancel.raise_if_cancelled()
            try:
                count = await token_counter(current)
            except (InferenceCancelledError, ProviderTimeoutError):
                raise
            except Exception as exc:  # noqa: BLE001 - adapter errors become safe protocol failures
                raise ProviderProtocolError("local tokenizer failed to count the request") from exc
            cancel.raise_if_cancelled()
            # A mandatory nonempty templated frame cannot contain zero tokens;
            # ModelRequest also requires a positive exact input count.
            if type(count) is not int or not 1 <= count < 1_000_000:
                raise ProviderProtocolError("local tokenizer returned an invalid token count")
            if count <= max_input_tokens:
                bounded = ModelRequest.model_validate({
                    **request.model_dump(), "messages": current,
                    "estimated_input_tokens": count, "max_input_tokens": max_input_tokens,
                })
                return BoundLocalRequest(request=bounded, omitted_history_hashes=tuple(omitted))
            # Policy, source context and the latest trusted result are immutable.
            # An accepted patch's full code remains in the private audit and can
            # be read through the broker; a receipt avoids paying for it twice.
            if len(current) <= 4:
                compacted = _patch_receipt(request, current)
                if compacted is not None:
                    omitted.append(hashlib.sha256(canonical_json_bytes([
                        message.model_dump(mode='json') for message in current[-2:]
                    ])).hexdigest())
                    current = compacted
                    continue
                raise WorkerLimitError("trusted context and latest tool result exceed the local token cap")
            pair = current[2:4]
            omitted.append(hashlib.sha256(canonical_json_bytes([
                message.model_dump(mode="json") for message in pair
            ])).hexdigest())
            current = current[:2] + current[4:]

    return await await_with_cancel(admit(), cancel=cancel, timeout_seconds=request.timeout_seconds)
