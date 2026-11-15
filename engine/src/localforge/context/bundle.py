"""Canonical ContextBundle construction and integrity helpers."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterable
from typing import Any
from uuid import UUID

from localforge.context.budget import canonical_json_bytes
from localforge.domain.execution import (
    ContextBundle,
    DiffItem,
    FileItem,
    InstructionItem,
    PreviousAttemptItem,
    TestItem,
)
from localforge.domain.task import TaskContract

UuidFactory = Callable[[bytes], UUID]


def canonical_sha256(value: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def deterministic_uuid4(seed: bytes) -> UUID:
    """Derive a repeatable UUID while retaining RFC 4122 version/variant bits."""

    raw = bytearray(hashlib.sha256(seed).digest()[:16])
    raw[6] = (raw[6] & 0x0F) | 0x40
    raw[8] = (raw[8] & 0x3F) | 0x80
    return UUID(bytes=bytes(raw))


def item_hash(item: InstructionItem | FileItem | DiffItem | TestItem | PreviousAttemptItem) -> str:
    return canonical_sha256(item.model_dump(mode="json", round_trip=True))


def build_context_bundle(
    *,
    source_revision: str,
    selection_policy_version: str,
    task_contract: TaskContract,
    instruction_items: Iterable[InstructionItem],
    file_items: Iterable[FileItem],
    diff_items: Iterable[DiffItem],
    test_items: Iterable[TestItem],
    previous_attempt_items: Iterable[PreviousAttemptItem],
    token_budget: int,
    estimated_tokens: int,
    omitted_item_hashes: Iterable[str],
    uuid_factory: UuidFactory | None = None,
) -> ContextBundle:
    """Build a bundle whose UUID and content hash are stable for stable input."""

    instructions = tuple(instruction_items)
    files = tuple(file_items)
    diffs = tuple(diff_items)
    tests = tuple(test_items)
    previous = tuple(previous_attempt_items)
    omitted = tuple(omitted_item_hashes)
    body: dict[str, Any] = {
        "schema_version": 1,
        "source_revision": source_revision,
        "selection_policy_version": selection_policy_version,
        "task_contract": task_contract.model_dump(mode="json", round_trip=True),
        "instruction_items": [item.model_dump(mode="json", round_trip=True) for item in instructions],
        "file_items": [item.model_dump(mode="json", round_trip=True) for item in files],
        "diff_items": [item.model_dump(mode="json", round_trip=True) for item in diffs],
        "test_items": [item.model_dump(mode="json", round_trip=True) for item in tests],
        "previous_attempt_items": [item.model_dump(mode="json", round_trip=True) for item in previous],
        "token_budget": token_budget,
        "estimated_tokens": estimated_tokens,
        "truncated": bool(omitted),
        "omitted_item_hashes": list(omitted),
    }
    factory = uuid_factory or deterministic_uuid4
    bundle_id = factory(canonical_json_bytes(body))
    if bundle_id.version != 4 or bundle_id.variant != "specified in RFC 4122":
        raise ValueError("context bundle ID factory must return an RFC 4122 UUID4")
    with_id = {"bundle_id": str(bundle_id), **body}
    return ContextBundle.model_validate(
        {
            "bundle_id": bundle_id,
            "source_revision": source_revision,
            "selection_policy_version": selection_policy_version,
            "task_contract": task_contract,
            "instruction_items": instructions,
            "file_items": files,
            "diff_items": diffs,
            "test_items": tests,
            "previous_attempt_items": previous,
            "token_budget": token_budget,
            "estimated_tokens": estimated_tokens,
            "truncated": bool(omitted),
            "omitted_item_hashes": omitted,
            "bundle_hash": canonical_sha256(with_id),
        }
    )


def recompute_bundle_hash(bundle: ContextBundle) -> str:
    document = bundle.model_dump(mode="json", round_trip=True, exclude={"bundle_hash"})
    return canonical_sha256(document)


def bundle_hash_is_valid(bundle: ContextBundle) -> bool:
    return bundle.bundle_hash == recompute_bundle_hash(bundle)


def render_context_parts(
    *,
    source_revision: str,
    selection_policy_version: str,
    task_contract: TaskContract,
    instruction_items: Iterable[InstructionItem],
    file_items: Iterable[FileItem],
    diff_items: Iterable[DiffItem],
    test_items: Iterable[TestItem],
    previous_attempt_items: Iterable[PreviousAttemptItem],
    truncated: bool,
) -> bytes:
    """Render the exact M5-facing context payload counted by M4.

    Bundle IDs, the bundle hash, per-item token estimates, and omission hashes
    are audit metadata and are deliberately not sent to the model.  Tool schema,
    message, tool-result, and history costs are reserved separately through
    ``ContextBudget``.
    """

    def render_item(item: object) -> dict[str, object]:
        assert isinstance(
            item, (InstructionItem, FileItem, DiffItem, TestItem, PreviousAttemptItem)
        )
        return item.model_dump(
            mode="json", round_trip=True, exclude={"token_estimate"}
        )

    document = {
        "schema_version": 1,
        "source_revision": source_revision,
        "selection_policy_version": selection_policy_version,
        "task_contract": task_contract.model_dump(mode="json", round_trip=True),
        "instruction_items": [render_item(item) for item in instruction_items],
        "file_items": [render_item(item) for item in file_items],
        "diff_items": [render_item(item) for item in diff_items],
        "test_items": [render_item(item) for item in test_items],
        "previous_attempt_items": [
            render_item(item) for item in previous_attempt_items
        ],
        "truncated": truncated,
    }
    return canonical_json_bytes(document)


def render_context_payload(bundle: ContextBundle) -> bytes:
    return render_context_parts(
        source_revision=bundle.source_revision,
        selection_policy_version=bundle.selection_policy_version,
        task_contract=bundle.task_contract,
        instruction_items=bundle.instruction_items,
        file_items=bundle.file_items,
        diff_items=bundle.diff_items,
        test_items=bundle.test_items,
        previous_attempt_items=bundle.previous_attempt_items,
        truncated=bundle.truncated,
    )
