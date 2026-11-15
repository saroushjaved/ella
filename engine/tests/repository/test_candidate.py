from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from localforge.errors import ExchangeValidationError
from localforge.repository.exchange import (
    CandidateBuilder,
    CandidateCommit,
    ExchangeManifest,
    ExchangeValidator,
    ImportedTree,
    SnapshotEntry,
    SnapshotManifest,
    build_exchange_manifest,
)
from localforge.repository.manager import RepositoryManager

NOW = datetime(2026, 9, 18, tzinfo=timezone.utc)
INTEGRATION_REF = "refs/localforge/integration"


@dataclass(frozen=True, slots=True)
class CandidateContext:
    manager: RepositoryManager
    state_root: Path
    project_id: UUID
    task_id: UUID
    task_base_sha: str
    snapshot: SnapshotManifest


def _entry(path: str, content: bytes, *, mode: str = "100644") -> SnapshotEntry:
    return SnapshotEntry(
        path=path,
        sha256=hashlib.sha256(content).hexdigest(),
        byte_length=len(content),
        mode=mode,
    )


def _snapshot_for_attempt(
    manager: RepositoryManager,
    *,
    project_id: UUID,
    task_id: UUID,
    attempt_id: UUID,
    task_base_sha: str,
) -> SnapshotManifest:
    workspace = manager.create_attempt_workspace(
        operation_id=uuid4(),
        project_id=project_id,
        task_id=task_id,
        attempt_id=attempt_id,
        base_sha=task_base_sha,
    )
    return manager.export_snapshot(workspace)


@pytest.fixture
def candidate_context(tmp_path: Path, clean_repository: Path) -> CandidateContext:
    state_root = tmp_path / "state"
    manager = RepositoryManager(clean_repository, state_root, clock=lambda: NOW)
    admission = manager.admit(create_repo=False, integration_ref=INTEGRATION_REF)
    project_id = uuid4()
    task_id = uuid4()
    snapshot = _snapshot_for_attempt(
        manager,
        project_id=project_id,
        task_id=task_id,
        attempt_id=uuid4(),
        task_base_sha=admission.initial_sha,
    )
    return CandidateContext(
        manager=manager,
        state_root=state_root,
        project_id=project_id,
        task_id=task_id,
        task_base_sha=admission.initial_sha,
        snapshot=snapshot,
    )


def _import_result(
    context: CandidateContext,
    *,
    label: str,
    snapshot: SnapshotManifest | None = None,
    changes: dict[str, bytes] | None = None,
    additions: dict[str, bytes] | None = None,
    deletions: set[str] | None = None,
    operation_id: UUID | None = None,
) -> tuple[UUID, ExchangeManifest, ImportedTree]:
    source = snapshot or context.snapshot
    changes = changes or {}
    additions = additions or {}
    deletions = deletions or set()
    operation_id = operation_id or uuid4()
    root = context.state_root / "exchange-results" / label
    root.mkdir(parents=True)
    entries: list[SnapshotEntry] = []

    for source_entry in source.entries:
        if source_entry.path in deletions:
            continue
        content = changes.get(source_entry.path)
        if content is None:
            content = (
                Path(source.root_path)
                .joinpath(*source_entry.path.split("/"))
                .read_bytes()
            )
        destination = root.joinpath(*source_entry.path.split("/"))
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
        entries.append(_entry(source_entry.path, content, mode=source_entry.mode))

    for path, content in additions.items():
        destination = root.joinpath(*path.split("/"))
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
        entries.append(_entry(path, content))

    manifest = build_exchange_manifest(
        operation_id=operation_id,
        source=source,
        exchange_path=root,
        entries=entries,
        created_at=NOW,
    )
    write_scope = tuple(
        sorted(
            {entry.path for entry in source.entries}
            | {entry.path for entry in entries},
            key=lambda item: item.encode("utf-8"),
        )
    )
    imported = ExchangeValidator(context.manager, clock=lambda: NOW).import_changes(
        manifest,
        source=source,
        write_scope=write_scope,
    )
    return operation_id, manifest, imported


def _parent_line(
    context: CandidateContext, candidate: CandidateCommit
) -> list[str]:
    repository = context.manager.require_admitted()
    return (
        context.manager.plumbing(
            repository,
            ["rev-list", "--parents", "-n", "1", candidate.commit_sha],
        )
        .stdout.decode("ascii")
        .strip()
        .split()
    )


def _assert_tree_matches_manifest(
    context: CandidateContext,
    candidate: CandidateCommit,
    manifest: ExchangeManifest,
) -> None:
    repository = context.manager.require_admitted()
    observed_tree = (
        context.manager.plumbing(
            repository,
            ["rev-parse", "--verify", f"{candidate.commit_sha}^{{tree}}"],
        )
        .stdout.decode("ascii")
        .strip()
    )
    assert candidate.tree_sha == observed_tree

    raw_entries = context.manager.plumbing(
        repository,
        ["ls-tree", "-r", "-z", "--full-tree", candidate.tree_sha],
    ).stdout
    observed: dict[str, tuple[str, str]] = {}
    for raw_entry in raw_entries.split(b"\0"):
        if not raw_entry:
            continue
        metadata, encoded_path = raw_entry.split(b"\t", 1)
        mode, kind, object_id = metadata.decode("ascii").split()
        assert kind == "blob"
        observed[encoded_path.decode("utf-8")] = (mode, object_id)

    expected = {entry.path: entry for entry in manifest.entries}
    assert set(observed) == set(expected)
    for path, (mode, object_id) in observed.items():
        content = context.manager.plumbing(
            repository, ["cat-file", "blob", object_id]
        ).stdout
        assert mode == expected[path].mode
        assert len(content) == expected[path].byte_length
        assert hashlib.sha256(content).hexdigest() == expected[path].sha256


def test_candidate_is_exact_single_parent_private_ref_and_idempotent(
    candidate_context: CandidateContext,
) -> None:
    operation_id, manifest, imported = _import_result(
        candidate_context,
        label="exact",
        changes={"tracked.txt": b"candidate version\n"},
        additions={"src/new.txt": b"new file\n"},
    )
    builder = CandidateBuilder(candidate_context.manager)

    first = builder.create(
        imported,
        operation_id=operation_id,
        task_base_sha=candidate_context.task_base_sha,
    )
    second = builder.create(
        imported,
        operation_id=operation_id,
        task_base_sha=candidate_context.task_base_sha,
    )

    expected_ref = (
        f"refs/localforge/candidates/{candidate_context.project_id.hex}/"
        f"{candidate_context.task_id.hex}/{candidate_context.snapshot.attempt_id.hex}"
    )
    assert first == second
    assert first.candidate_ref == expected_ref
    assert first.result_manifest_hash == manifest.manifest_hash
    assert first.source_manifest_hash == candidate_context.snapshot.manifest_hash
    assert candidate_context.manager.read_ref(expected_ref) == first.commit_sha
    assert _parent_line(candidate_context, first) == [
        first.commit_sha,
        candidate_context.task_base_sha,
    ]
    _assert_tree_matches_manifest(candidate_context, first, manifest)


def test_candidate_rejects_staging_content_tampered_after_import(
    candidate_context: CandidateContext,
) -> None:
    operation_id, _, imported = _import_result(
        candidate_context,
        label="tampered-staging",
        changes={"tracked.txt": b"candidate version\n"},
    )
    tracked = Path(imported.staging_path) / "tracked.txt"
    tampered = bytearray(tracked.read_bytes())
    tampered[0] ^= 1
    tracked.write_bytes(tampered)

    with pytest.raises(ExchangeValidationError, match="hash changed"):
        CandidateBuilder(candidate_context.manager).create(
            imported,
            operation_id=operation_id,
            task_base_sha=candidate_context.task_base_sha,
        )


def test_candidate_ref_collision_with_different_tree_is_rejected(
    candidate_context: CandidateContext,
) -> None:
    first_operation, _, first_imported = _import_result(
        candidate_context,
        label="collision-first",
        changes={"tracked.txt": b"first result\n"},
    )
    builder = CandidateBuilder(candidate_context.manager)
    first = builder.create(
        first_imported,
        operation_id=first_operation,
        task_base_sha=candidate_context.task_base_sha,
    )
    second_operation, _, second_imported = _import_result(
        candidate_context,
        label="collision-second",
        changes={"tracked.txt": b"different result\n"},
    )

    with pytest.raises(ExchangeValidationError, match="unexpected tree"):
        builder.create(
            second_imported,
            operation_id=second_operation,
            task_base_sha=candidate_context.task_base_sha,
        )

    assert candidate_context.manager.read_ref(first.candidate_ref) == first.commit_sha


def test_second_repair_is_flattened_with_prior_and_new_changes(
    candidate_context: CandidateContext,
) -> None:
    builder = CandidateBuilder(candidate_context.manager)
    first_operation, first_manifest, first_imported = _import_result(
        candidate_context,
        label="repair-one",
        changes={"tracked.txt": b"repair one\n"},
        additions={"repair/earlier.txt": b"earlier change\n"},
    )
    first = builder.create(
        first_imported,
        operation_id=first_operation,
        task_base_sha=candidate_context.task_base_sha,
    )

    second_snapshot = _snapshot_for_attempt(
        candidate_context.manager,
        project_id=candidate_context.project_id,
        task_id=candidate_context.task_id,
        attempt_id=uuid4(),
        task_base_sha=first.commit_sha,
    )
    assert {entry.path for entry in second_snapshot.entries} == {
        "repair/earlier.txt",
        "tracked.txt",
    }
    second_operation, second_manifest, second_imported = _import_result(
        candidate_context,
        label="repair-two",
        snapshot=second_snapshot,
        additions={"repair/new.txt": b"new change\n"},
    )
    second = builder.create(
        second_imported,
        operation_id=second_operation,
        task_base_sha=candidate_context.task_base_sha,
    )

    assert first.result_manifest_hash == first_manifest.manifest_hash
    assert second.result_manifest_hash == second_manifest.manifest_hash
    assert first.candidate_ref != second.candidate_ref
    assert _parent_line(candidate_context, first) == [
        first.commit_sha,
        candidate_context.task_base_sha,
    ]
    assert _parent_line(candidate_context, second) == [
        second.commit_sha,
        candidate_context.task_base_sha,
    ]
    assert {entry.path for entry in second_manifest.entries} == {
        "repair/earlier.txt",
        "repair/new.txt",
        "tracked.txt",
    }
    _assert_tree_matches_manifest(candidate_context, second, second_manifest)
