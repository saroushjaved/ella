"""Immutable, source-fenced inputs for cumulative local repairs."""

from __future__ import annotations

import hashlib
from pathlib import Path

from pydantic import UUID4, Field

from localforge.conductor.recovery_records import (
    MAX_RECORD_BYTES,
    read_record,
    record_path,
)
from localforge.domain._base import SchemaModel, Sha256
from localforge.domain.attempt import AttemptStatus, FailureClass
from localforge.errors import ContextSourceError
from localforge.repository.exchange import (
    CandidateCommit,
    ExchangeLimits,
    ExchangeManifest,
    GitTreeReader,
    SnapshotEntry,
    SnapshotManifest,
)
from localforge.repository.integration import IntegrationState, IntegrationStore
from localforge.repository.worktrees import _WorkspaceMarker
from localforge.sandbox.staging import git_tree_sha
from localforge.security import (
    copy_verified_regular_file,
    inspect_directory,
    inspect_regular_file,
    path_is_within_scope,
    read_verified_regular_file,
)
from localforge.tools.workspace import scan_workspace


class RepairInput(SchemaModel):
    attempt_id: UUID4
    source_manifest_hash: Sha256
    previous_attempt_id: UUID4
    previous_session_id: UUID4
    previous_version: int = Field(ge=0)
    checkpoint_manifest_hash: Sha256


def validate_source_scope(manager, source, task):
    """Check the complete cumulative delta, including inherited edits and modes."""
    reader = GitTreeReader(manager)
    base = {entry.path: SnapshotEntry(path=entry.path, mode=entry.mode,
        byte_length=entry.byte_length, sha256=hashlib.sha256(reader.blob(entry)).hexdigest())
        for entry in reader.entries(source.source_revision, limits=ExchangeLimits())}
    actual = {entry.path: entry for entry in source.entries}
    changed = {path for path in base.keys() | actual.keys() if base.get(path) != actual.get(path)}
    if any(not path_is_within_scope(path, task.write_scope) for path in changed):
        raise ContextSourceError('repair input changes a protected or out-of-scope file')
    return changed


def _verify_snapshot(snapshot, *, trusted_root):
    inspect_directory(Path(snapshot.root_path), trusted_root=trusted_root)
    observed = scan_workspace(Path(snapshot.root_path), allow_worktree_git_pointer=False)
    if {(entry.path, entry.sha256, entry.byte_length, entry.mode) for entry in snapshot.entries} != {
        (entry.path, entry.sha256, entry.byte_length, entry.mode) for entry in observed.files
    }:
        raise ContextSourceError('repair snapshot differs from its immutable manifest')


def _prior_snapshot(manager, store, state_root, task, previous):
    interrupted = previous.status in {AttemptStatus.INTERRUPTED, AttemptStatus.CANCELLED}
    repairable = (previous.status is AttemptStatus.FAILED and previous.failure_class in {
        FailureClass.IMPLEMENTATION, FailureClass.VERIFICATION, FailureClass.INTEGRATION,
        FailureClass.TIMEOUT, FailureClass.ENVIRONMENT}) or (
        previous.status is AttemptStatus.PASSED and previous.failure_class is FailureClass.INTEGRATION
        and previous.candidate_ref is not None)
    if previous.task_id != task.id or not (interrupted or repairable):
        raise ContextSourceError('repair source is not a settled repairable attempt')
    marker_path = (manager.state_root / 'worktree-markers' / task.project_id.hex
                   / task.id.hex / f'{previous.id.hex}.json')
    data, _, _ = read_verified_regular_file(marker_path, trusted_root=manager.state_root,
                                           max_bytes=MAX_RECORD_BYTES)
    marker = _WorkspaceMarker.model_validate_json(data)
    if (marker.project_id != task.project_id or marker.task_id != task.id
        or marker.attempt_id != previous.id or marker.source_revision != previous.base_sha
        or marker.path != previous.workspace_path or not marker.materialized):
        raise ContextSourceError('repair workspace ownership differs from the previous attempt')
    source_base = (manager.state_root / 'exchanges' / task.project_id.hex / task.id.hex
                   / previous.id.hex / marker.operation_id.hex)
    data, _, _ = read_verified_regular_file(source_base / 'snapshot.json',
        trusted_root=manager.state_root, max_bytes=MAX_RECORD_BYTES)
    source = SnapshotManifest.model_validate_json(data)
    if (source.operation_id != marker.operation_id or source.project_id != task.project_id
        or source.task_id != task.id or source.attempt_id != previous.id
        or source.source_revision != previous.base_sha or source.manifest_hash != previous.input_manifest_hash
        or Path(source.root_path) != source_base / 'source'):
        raise ContextSourceError('repair input does not bind the claimed original source')
    _verify_snapshot(source, trusted_root=manager.state_root)
    frozen_path = record_path(state_root, 'frozen', previous.id)
    if interrupted or not frozen_path.exists():
        if previous.candidate_ref:
            raise ContextSourceError('repair candidate is missing its frozen checkpoint')
        # A failure before freezing still retains its immutable input. A repair
        # that never edited must not discard an earlier cumulative checkpoint.
        validate_source_scope(manager, source, task)
        validate_repair_record(manager, store, state_root, task, previous, source)
        return source
    frozen = read_record(frozen_path, 'frozen', SnapshotManifest, state_root=state_root)
    if (frozen.project_id != task.project_id or frozen.task_id != task.id
        or frozen.attempt_id != previous.id or frozen.source_revision != previous.base_sha
        or frozen.operation_id != marker.operation_id
        or Path(frozen.root_path) != state_root / 'exchanges' / previous.id.hex):
        raise ContextSourceError('repair snapshot identity differs from the previous attempt')
    _verify_snapshot(frozen, trusted_root=state_root)
    validate_source_scope(manager, frozen, task)
    if previous.status is AttemptStatus.PASSED:
        candidate = read_record(record_path(state_root, 'candidate', previous.id), 'candidate',
                                CandidateCommit, state_root=state_root)
        exchange = read_record(record_path(state_root, 'exchange', previous.id), 'exchange',
                               ExchangeManifest, state_root=state_root)
        if (previous.failure_class is not FailureClass.INTEGRATION
            or candidate.attempt_id != previous.id or candidate.task_id != task.id
            or candidate.project_id != task.project_id or candidate.operation_id != frozen.operation_id
            or candidate.source_revision != previous.base_sha or candidate.base_revision != previous.base_sha
            or candidate.source_manifest_hash != previous.input_manifest_hash
            or exchange.operation_id != frozen.operation_id or exchange.project_id != task.project_id
            or exchange.task_id != task.id or exchange.attempt_id != previous.id
            or exchange.source_revision != previous.base_sha
            or exchange.source_manifest_hash != previous.input_manifest_hash
            or exchange.exchange_path != frozen.root_path or exchange.entries != frozen.entries
            or exchange.manifest_hash != candidate.result_manifest_hash
            or candidate.candidate_ref != previous.candidate_ref
            or manager.read_ref(candidate.candidate_ref) != candidate.commit_sha
            or git_tree_sha(Path(frozen.root_path), frozen.entries,
                            oid_hex_length=len(candidate.tree_sha)) != candidate.tree_sha):
            raise ContextSourceError('repair candidate provenance is invalid')
        reader = GitTreeReader(manager)
        repository = manager.require_admitted()
        parents = manager.plumbing(repository,
            ['rev-list', '--parents', '-n', '1', candidate.commit_sha]).stdout.decode().split()
        if (parents != [candidate.commit_sha, previous.base_sha]
            or reader.tree_sha(candidate.commit_sha) != candidate.tree_sha):
            raise ContextSourceError('repair candidate tree or original parent changed')
        rows = store.database.fetch_all('SELECT id FROM integrations WHERE task_id=?', (str(task.id),))
        intents = (IntegrationStore(store.database).get(row['id']) for row in rows)
        if not any(intent.state is IntegrationState.REJECTED
                   and intent.candidate_sha == candidate.commit_sha for intent in intents):
            raise ContextSourceError('repair candidate lacks a durable rejected integration')
    return frozen


def seed_workspace(manager, store, state_root, task, previous, workspace):
    """Copy only verified scoped changes into a fresh worktree at the original base."""
    marker = (manager.state_root / 'worktree-markers' / task.project_id.hex / task.id.hex
              / f'{previous.id.hex}.json')
    if not marker.exists():
        # Older worker failures may have no frozen checkpoint. Do not use mutable
        # worker directories or invent an input from an uncommitted worktree.
        if previous.candidate_ref or record_path(state_root, 'frozen', previous.id).exists():
            raise ContextSourceError('repair checkpoint is missing its workspace ownership')
        return None
    frozen = _prior_snapshot(manager, store, state_root, task, previous)
    if frozen.source_revision != workspace.source_revision:
        raise ContextSourceError('repair snapshot has a different original task base')
    changed = validate_source_scope(manager, frozen, task)
    entries = {entry.path: entry for entry in frozen.entries}
    root = Path(workspace.path)
    # Remove changed old files first, allowing a scoped file/directory replacement.
    for relative in sorted(changed, reverse=True):
        destination = root.joinpath(*relative.split('/'))
        if destination.is_file():
            inspect_regular_file(destination, trusted_root=root)
            destination.unlink()
    # Empty old directories can obstruct file replacements; only remove empty
    # parents of changed paths, never recursively delete an existing tree.
    for relative in sorted(changed, reverse=True):
        directory = root.joinpath(*relative.split('/'))
        while directory != root:
            if directory.is_dir():
                try:
                    directory.rmdir()
                except OSError:
                    break
            directory = directory.parent
    for relative in sorted(changed):
        entry = entries.get(relative)
        if entry is not None:
            copy_verified_regular_file(Path(frozen.root_path).joinpath(*relative.split('/')),
                root.joinpath(*relative.split('/')), expected_size=entry.byte_length,
                expected_sha256=entry.sha256, trusted_root=Path(frozen.root_path), destination_root=root)
    return frozen


def validate_repair_record(manager, store, state_root, task, attempt, source):
    path = record_path(state_root, 'repair_input', attempt.id)
    if not path.exists():
        if validate_source_scope(manager, source, task):
            raise ContextSourceError('cumulative source is missing its repair lineage')
        return
    record = read_record(path, 'repair_input', RepairInput, state_root=state_root)
    previous = store.get_attempt(record.previous_attempt_id)
    if (record.attempt_id != attempt.id or record.source_manifest_hash != source.manifest_hash
        or attempt.previous_attempt_id != record.previous_attempt_id or previous is None
        or previous.ordinal >= attempt.ordinal or previous.base_sha != attempt.base_sha
        or previous.session_id != record.previous_session_id or previous.version != record.previous_version):
        raise ContextSourceError('repair input lineage differs from persisted state')
    frozen = _prior_snapshot(manager, store, state_root, task, previous)
    if frozen.manifest_hash != record.checkpoint_manifest_hash or frozen.entries != source.entries:
        raise ContextSourceError('repair input differs from the retained checkpoint')
