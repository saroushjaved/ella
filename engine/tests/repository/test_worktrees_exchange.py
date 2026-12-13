from __future__ import annotations

import hashlib
import os
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

import pytest

import localforge.repository.exchange as exchange_module
from localforge.errors import ExchangeValidationError, PathSecurityError, RepositoryError
from localforge.repository.exchange import (
    ExchangeLimits,
    ExchangeManifest,
    ExchangeValidator,
    SnapshotEntry,
    SnapshotManifest,
    build_exchange_manifest,
    build_snapshot_manifest,
)
from localforge.repository.manager import RepositoryManager
from localforge.repository.worktrees import Workspace



NOW = datetime(2026, 9, 18, tzinfo=timezone.utc)
INTEGRATION_REF = "refs/localforge/integration"


@dataclass(frozen=True, slots=True)
class ExchangeContext:
    manager: RepositoryManager
    workspace: Workspace
    snapshot: SnapshotManifest
    state_root: Path


def _manager(repository: Path, state_root: Path) -> RepositoryManager:
    manager = RepositoryManager(repository, state_root, clock=lambda: NOW)
    manager.admit(create_repo=False, integration_ref=INTEGRATION_REF)
    return manager


def _workspace(manager: RepositoryManager) -> Workspace:
    admission = manager.require_admitted()
    return manager.create_attempt_workspace(
        operation_id=uuid4(),
        project_id=uuid4(),
        task_id=uuid4(),
        attempt_id=uuid4(),
        base_sha=admission.initial_sha,
    )


@pytest.fixture
def exchange_context(tmp_path: Path, clean_repository: Path) -> ExchangeContext:
    state_root = tmp_path / "state"
    manager = _manager(clean_repository, state_root)
    workspace = _workspace(manager)
    return ExchangeContext(
        manager=manager,
        workspace=workspace,
        snapshot=manager.export_snapshot(workspace),
        state_root=state_root,
    )


def _entry(path: str, content: bytes, *, mode: str = "100644") -> SnapshotEntry:
    return SnapshotEntry(
        path=path,
        sha256=hashlib.sha256(content).hexdigest(),
        byte_length=len(content),
        mode=mode,
    )


def _exchange_result(
    context: ExchangeContext,
    name: str,
    *,
    changes: dict[str, bytes] | None = None,
    additions: dict[str, bytes] | None = None,
    deletions: set[str] | None = None,
) -> tuple[Path, ExchangeManifest]:
    changes = changes or {}
    additions = additions or {}
    deletions = deletions or set()
    root = context.state_root / "exchange-results" / name
    root.mkdir(parents=True)
    entries: list[SnapshotEntry] = []

    for source_entry in context.snapshot.entries:
        if source_entry.path in deletions:
            continue
        content = changes.get(source_entry.path)
        if content is None:
            content = (
                Path(context.snapshot.root_path)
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

    return root, build_exchange_manifest(
        operation_id=uuid4(),
        source=context.snapshot,
        exchange_path=root,
        entries=entries,
        created_at=NOW,
    )


def _import(
    context: ExchangeContext,
    manifest: ExchangeManifest,
    *,
    scope: tuple[str, ...] = ("tracked.txt",),
    limits: ExchangeLimits | None = None,
):
    return ExchangeValidator(
        context.manager,
        limits=limits,
        clock=lambda: NOW,
    ).import_changes(manifest, source=context.snapshot, write_scope=scope)


def test_manifest_builders_accept_typed_contract_values(tmp_path: Path) -> None:
    entry = _entry("tracked.txt", b"original\n")
    source = build_snapshot_manifest(
        operation_id=uuid4(),
        project_id=uuid4(),
        task_id=uuid4(),
        attempt_id=uuid4(),
        source_revision="0" * 40,
        root_path=tmp_path.resolve(),
        entries=(entry,),
        created_at=NOW,
    )

    result = build_exchange_manifest(
        operation_id=uuid4(),
        source=source,
        exchange_path=tmp_path.resolve(),
        entries=(entry,),
        created_at=NOW,
    )

    assert source.file_count == result.file_count == 1
    assert source.manifest_hash == result.source_manifest_hash
    assert result.frozen is True


def test_attempt_worktree_is_id_derived_locked_and_detached(
    tmp_path: Path, clean_repository: Path
) -> None:
    state_root = tmp_path / "state"
    manager = _manager(clean_repository, state_root)
    operation_id = uuid4()
    project_id = uuid4()
    task_id = uuid4()
    attempt_id = uuid4()
    admission = manager.require_admitted()

    workspace = manager.create_attempt_workspace(
        operation_id=operation_id,
        project_id=project_id,
        task_id=task_id,
        attempt_id=attempt_id,
        base_sha=admission.initial_sha,
    )

    expected_path = (
        state_root / "worktrees" / project_id.hex / task_id.hex / attempt_id.hex
    ).resolve()
    assert Path(workspace.path) == expected_path
    assert Path(workspace.marker_path) == (
        state_root
        / "worktree-markers"
        / project_id.hex
        / task_id.hex
        / f"{attempt_id.hex}.json"
    ).resolve()
    assert (expected_path / ".git").is_file()
    assert (expected_path / "tracked.txt").read_text(encoding="utf-8") == "original\n"

    symbolic = manager.git.run(
        ["-C", str(expected_path), "symbolic-ref", "-q", "HEAD"], check=False
    )
    assert symbolic.returncode == 1
    assert (
        manager.git.run(["-C", str(expected_path), "rev-parse", "HEAD"])
        .stdout.decode("ascii")
        .strip()
        == admission.initial_sha
    )
    worktree_listing = manager.git.run(
        ["worktree", "list", "--porcelain"], git_dir=admission.common_dir
    ).stdout.decode("utf-8")
    matching_record = next(
        record
        for record in worktree_listing.split("\n\n")
        if str(expected_path).replace("\\", "/")
        in record.replace("\\", "/")
    )
    assert "detached" in matching_record.splitlines()
    assert any(line.startswith("locked localforge-operation-") for line in matching_record.splitlines())


def test_workspace_marker_is_idempotent_and_rejects_base_mismatch(
    tmp_path: Path,
    clean_repository: Path,
    run_git,
) -> None:
    manager = _manager(clean_repository, tmp_path / "state")
    admission = manager.require_admitted()
    identifiers: dict[str, UUID] = {
        "operation_id": uuid4(),
        "project_id": uuid4(),
        "task_id": uuid4(),
        "attempt_id": uuid4(),
    }
    first = manager.create_attempt_workspace(
        **identifiers, base_sha=admission.initial_sha
    )
    marker_bytes = Path(first.marker_path).read_bytes()

    second = manager.create_attempt_workspace(
        **identifiers, base_sha=admission.initial_sha
    )

    assert second == first
    assert Path(first.marker_path).read_bytes() == marker_bytes

    (clean_repository / "tracked.txt").write_text("second commit\n", encoding="utf-8")
    run_git(clean_repository, "add", "--", "tracked.txt")
    run_git(clean_repository, "commit", "--quiet", "-m", "second")
    different_base = run_git(clean_repository, "rev-parse", "HEAD").stdout.strip()
    with pytest.raises(RepositoryError, match="owned by another operation"):
        manager.create_attempt_workspace(**identifiers, base_sha=different_base)


def test_exported_snapshot_is_git_free_and_matches_source_tree(
    exchange_context: ExchangeContext,
) -> None:
    snapshot = exchange_context.snapshot
    root = Path(snapshot.root_path)

    assert snapshot.source_revision == exchange_context.workspace.source_revision
    assert [entry.path for entry in snapshot.entries] == ["tracked.txt"]
    assert (root / "tracked.txt").read_text(encoding="utf-8") == "original\n"
    assert all(".git" not in path.parts for path in root.rglob("*"))
    assert not (root / ".git").exists()


def test_worktree_edits_export_and_reach_flattened_candidate(
    tmp_path: Path,
    clean_repository: Path,
) -> None:
    state_root = tmp_path / "state"
    manager = _manager(clean_repository, state_root)
    admission = manager.require_admitted()

    def write_blob(content: bytes) -> str:
        return manager.plumbing(
            admission,
            ["hash-object", "-w", "--stdin"],
            input_bytes=content,
        ).stdout.decode("ascii").strip()

    tree = manager.plumbing(
        admission,
        ["mktree"],
        input_bytes=(
            f"100644 blob {write_blob(b'remove me\n')}\tremove-me.txt\n"
            f"100755 blob {write_blob(b'#!/bin/sh\necho executable\n')}\tscript.sh\n"
            f"100644 blob {write_blob(b'original\n')}\ttracked.txt\n"
        ).encode("ascii"),
    ).stdout.decode("ascii").strip()
    task_base_sha = manager.plumbing(
        admission,
        ["commit-tree", tree, "-p", admission.initial_sha],
        input_bytes=b"worktree export fixture\n",
        environment=manager.identity_environment_at(NOW),
    ).stdout.decode("ascii").strip()
    workspace = manager.create_attempt_workspace(
        operation_id=uuid4(),
        project_id=uuid4(),
        task_id=uuid4(),
        attempt_id=uuid4(),
        base_sha=task_base_sha,
    )
    workspace_root = Path(workspace.path)
    (workspace_root / "tracked.txt").write_bytes(b"edited in worktree\n")
    (workspace_root / "remove-me.txt").unlink()
    added = workspace_root / "added" / "worker.txt"
    added.parent.mkdir()
    added.write_bytes(b"new from worktree\n")

    snapshot = manager.export_snapshot(workspace)
    assert manager.export_snapshot(workspace) == snapshot
    assert [entry.path for entry in snapshot.entries] == [
        "added/worker.txt",
        "script.sh",
        "tracked.txt",
    ]
    assert next(entry for entry in snapshot.entries if entry.path == "script.sh").mode == (
        "100755"
    )
    snapshot_root = Path(snapshot.root_path)
    assert (snapshot_root / "tracked.txt").read_text(encoding="utf-8") == (
        "edited in worktree\n"
    )
    assert (snapshot_root / "added" / "worker.txt").read_text(encoding="utf-8") == (
        "new from worktree\n"
    )
    assert not (snapshot_root / "remove-me.txt").exists()
    assert not (snapshot_root / ".git").exists()

    exchange_root = state_root / "exchange-results" / "worktree-edits"
    for entry in snapshot.entries:
        source = snapshot_root.joinpath(*entry.path.split("/"))
        destination = exchange_root.joinpath(*entry.path.split("/"))
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(source.read_bytes())
    operation_id = uuid4()
    exchange = build_exchange_manifest(
        operation_id=operation_id,
        source=snapshot,
        exchange_path=exchange_root,
        entries=snapshot.entries,
        created_at=NOW,
    )
    imported = manager.import_changes(
        exchange,
        source=snapshot,
        write_scope=("added", "tracked.txt"),
    )
    candidate = manager.create_candidate(
        imported,
        operation_id=operation_id,
        task_base_sha=task_base_sha,
    )

    tree_output = manager.plumbing(
        admission,
        ["ls-tree", "-r", "--name-only", candidate.tree_sha],
    ).stdout.decode("utf-8").splitlines()
    assert tree_output == ["added/worker.txt", "script.sh", "tracked.txt"]
    executable_tree_entry = manager.plumbing(
        admission,
        ["ls-tree", candidate.tree_sha, "--", "script.sh"],
    ).stdout
    assert executable_tree_entry.startswith(b"100755 blob ")
    tracked = manager.plumbing(
        admission,
        ["show", f"{candidate.commit_sha}:tracked.txt"],
    ).stdout
    assert tracked == b"edited in worktree\n"


def test_export_rejects_nested_git_metadata(
    tmp_path: Path, clean_repository: Path
) -> None:
    manager = _manager(clean_repository, tmp_path / "state")
    workspace = _workspace(manager)
    (Path(workspace.path) / "nested" / ".git").mkdir(parents=True)

    with pytest.raises(PathSecurityError, match="Git metadata"):
        manager.export_snapshot(workspace)


def test_attempt_materialization_rejects_git_symlink_entries(
    tmp_path: Path,
    clean_repository: Path,
) -> None:
    manager = _manager(clean_repository, tmp_path / "state")
    admission = manager.require_admitted()
    target_blob = manager.plumbing(
        admission,
        ["hash-object", "-w", "--stdin"],
        input_bytes=b"tracked.txt",
    ).stdout.decode("ascii").strip()
    tree = manager.plumbing(
        admission,
        ["mktree"],
        input_bytes=f"120000 blob {target_blob}\tlink.txt\n".encode("ascii"),
    ).stdout.decode("ascii").strip()
    commit = manager.plumbing(
        admission,
        ["commit-tree", tree, "-p", admission.initial_sha],
        input_bytes=b"symlink fixture\n",
        environment=manager.identity_environment_at(NOW),
    ).stdout.decode("ascii").strip()

    with pytest.raises(ExchangeValidationError, match="Git symlinks"):
        manager.create_attempt_workspace(
            operation_id=uuid4(),
            project_id=uuid4(),
            task_id=uuid4(),
            attempt_id=uuid4(),
            base_sha=commit,
        )


def test_import_rejects_unexpected_empty_directory(
    exchange_context: ExchangeContext,
) -> None:
    root, manifest = _exchange_result(exchange_context, "unexpected-empty-directory")
    (root / "unexpected-empty").mkdir()

    with pytest.raises(ExchangeValidationError, match="unexpected directory"):
        _import(exchange_context, manifest)


def test_physical_inventory_applies_size_bound_before_hashing(
    exchange_context: ExchangeContext,
) -> None:
    root, manifest = _exchange_result(exchange_context, "physical-size-bound")
    declared_length = manifest.entries[0].byte_length
    (root / "tracked.txt").write_bytes(b"x" * (declared_length + 1))

    with pytest.raises(ExchangeValidationError, match="per-file limit"):
        _import(
            exchange_context,
            manifest,
            limits=ExchangeLimits(
                max_file_bytes=declared_length,
                max_total_bytes=declared_length + 1,
            ),
        )


def test_valid_in_scope_import_copies_complete_tree_to_staging(
    exchange_context: ExchangeContext,
) -> None:
    root, manifest = _exchange_result(
        exchange_context,
        "valid",
        changes={"tracked.txt": b"worker change\n"},
        additions={"allowed/new.txt": b"new file\n"},
    )

    imported = _import(
        exchange_context,
        manifest,
        scope=("tracked.txt", "allowed"),
    )

    assert imported.changed_paths == ("allowed/new.txt", "tracked.txt")
    assert imported.deleted_paths == ()
    staging = Path(imported.staging_path)
    assert (staging / "tracked.txt").read_bytes() == b"worker change\n"
    assert (staging / "allowed" / "new.txt").read_bytes() == b"new file\n"
    assert root != staging


def test_idempotent_import_revalidates_exchange_source(
    exchange_context: ExchangeContext,
) -> None:
    root, manifest = _exchange_result(
        exchange_context,
        "idempotent-source-revalidation",
        changes={"tracked.txt": b"worker change\n"},
    )
    first = _import(exchange_context, manifest)
    assert (Path(first.staging_path) / "tracked.txt").read_bytes() == b"worker change\n"

    (root / "tracked.txt").write_bytes(b"mutated bytes\n")

    with pytest.raises(ExchangeValidationError, match="length|hash"):
        _import(exchange_context, manifest)


@pytest.mark.parametrize(
    ("changes", "additions", "deletions", "scope", "forbidden_path"),
    [
        ({}, {"outside/new.txt": b"new\n"}, set(), ("allowed",), "outside/new.txt"),
        ({}, {}, {"tracked.txt"}, ("allowed",), "tracked.txt"),
    ],
)
def test_out_of_scope_addition_or_deletion_is_rejected(
    exchange_context: ExchangeContext,
    changes: dict[str, bytes],
    additions: dict[str, bytes],
    deletions: set[str],
    scope: tuple[str, ...],
    forbidden_path: str,
) -> None:
    _, manifest = _exchange_result(
        exchange_context,
        f"out-of-scope-{uuid4().hex}",
        changes=changes,
        additions=additions,
        deletions=deletions,
    )

    with pytest.raises(ExchangeValidationError, match=forbidden_path.replace(".", r"\.")):
        _import(exchange_context, manifest, scope=scope)


def test_hash_mismatch_is_rejected(exchange_context: ExchangeContext) -> None:
    _, valid = _exchange_result(
        exchange_context,
        "bad-hash",
        changes={"tracked.txt": b"worker change\n"},
    )
    wrong_entry = valid.entries[0].model_copy(update={"sha256": "0" * 64})
    manifest = build_exchange_manifest(
        operation_id=valid.operation_id,
        source=exchange_context.snapshot,
        exchange_path=Path(valid.exchange_path),
        entries=(wrong_entry,),
        created_at=NOW,
    )

    with pytest.raises(ExchangeValidationError, match="hash"):
        _import(exchange_context, manifest)


@pytest.mark.parametrize("case", ["missing", "extra"])
def test_missing_or_extra_physical_file_is_rejected(
    exchange_context: ExchangeContext, case: str
) -> None:
    root, manifest = _exchange_result(
        exchange_context,
        f"physical-{case}",
        changes={"tracked.txt": b"worker change\n"},
    )
    if case == "missing":
        (root / "tracked.txt").unlink()
    else:
        (root / "undeclared.txt").write_text("undeclared\n", encoding="utf-8")

    with pytest.raises(ExchangeValidationError, match="physical exchange inventory"):
        _import(exchange_context, manifest)


def test_file_count_limit_is_enforced(exchange_context: ExchangeContext) -> None:
    _, manifest = _exchange_result(
        exchange_context,
        "count-limit",
        additions={"tracked-2.txt": b"two\n"},
    )

    with pytest.raises(ExchangeValidationError, match="file-count"):
        _import(
            exchange_context,
            manifest,
            scope=("tracked.txt", "tracked-2.txt"),
            limits=ExchangeLimits(max_files=1),
        )


@pytest.mark.parametrize(
    ("limits", "message"),
    [
        (ExchangeLimits(max_file_bytes=4, max_total_bytes=100), "per-file"),
        (ExchangeLimits(max_file_bytes=100, max_total_bytes=4), "aggregate"),
    ],
)
def test_file_size_limits_are_enforced(
    exchange_context: ExchangeContext,
    limits: ExchangeLimits,
    message: str,
) -> None:
    _, manifest = _exchange_result(
        exchange_context,
        f"size-limit-{message}",
        changes={"tracked.txt": b"too large\n"},
    )

    with pytest.raises(ExchangeValidationError, match=message):
        _import(exchange_context, manifest, limits=limits)


def test_symlink_in_exchange_is_rejected_when_supported(
    exchange_context: ExchangeContext,
) -> None:
    root = exchange_context.state_root / "exchange-results" / "symlink"
    root.mkdir(parents=True)
    target = root / "target.txt"
    target.write_bytes(b"target\n")
    link = root / "tracked.txt"
    try:
        link.symlink_to(target)
    except (NotImplementedError, OSError) as exc:
        pytest.skip(f"symlink creation is unavailable: {exc}")
    manifest = build_exchange_manifest(
        operation_id=uuid4(),
        source=exchange_context.snapshot,
        exchange_path=root,
        entries=(_entry("tracked.txt", b"target\n"), _entry("target.txt", b"target\n")),
        created_at=NOW,
    )

    with pytest.raises(PathSecurityError, match="symlinks|reparse"):
        _import(exchange_context, manifest, scope=("tracked.txt", "target.txt"))


def test_hardlink_in_exchange_is_rejected_when_supported(
    exchange_context: ExchangeContext,
) -> None:
    root = exchange_context.state_root / "exchange-results" / "hardlink"
    root.mkdir(parents=True)
    tracked = root / "tracked.txt"
    tracked.write_bytes(b"original\n")
    hardlink = root / "hardlink.txt"
    try:
        os.link(tracked, hardlink)
    except (NotImplementedError, OSError) as exc:
        pytest.skip(f"hardlink creation is unavailable: {exc}")
    manifest = build_exchange_manifest(
        operation_id=uuid4(),
        source=exchange_context.snapshot,
        exchange_path=root,
        entries=(
            _entry("hardlink.txt", b"original\n"),
            _entry("tracked.txt", b"original\n"),
        ),
        created_at=NOW,
    )

    with pytest.raises(PathSecurityError, match="hardlinked"):
        _import(exchange_context, manifest, scope=("hardlink.txt", "tracked.txt"))


@pytest.mark.skipif(os.name != "nt", reason="exercises a Windows exchange-root junction")
def test_exchange_root_junction_is_rejected_without_touching_target(
    exchange_context: ExchangeContext,
) -> None:
    allowed_root = exchange_context.state_root / "exchange-results"
    allowed_root.mkdir(parents=True, exist_ok=True)
    target = allowed_root / "junction-target"
    target.mkdir()
    content = (
        Path(exchange_context.snapshot.root_path) / "tracked.txt"
    ).read_bytes()
    tracked = target / "tracked.txt"
    tracked.write_bytes(content)
    junction = allowed_root / "junction-root"
    command_processor = (
        Path(os.environ.get("SystemRoot", r"C:\Windows"))
        / "System32"
        / "cmd.exe"
    )
    created = subprocess.run(
        [str(command_processor), "/d", "/c", "mklink", "/J", str(junction), str(target)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=10,
        check=False,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if created.returncode != 0:
        pytest.skip(
            "directory junction creation is unavailable: "
            + created.stderr.decode(errors="replace").strip()
        )
    manifest = build_exchange_manifest(
        operation_id=uuid4(),
        source=exchange_context.snapshot,
        exchange_path=junction,
        entries=(_entry("tracked.txt", content),),
        created_at=NOW,
    )

    try:
        with pytest.raises(PathSecurityError, match="reparse"):
            _import(exchange_context, manifest)
    finally:
        os.rmdir(junction)

    assert tracked.read_bytes() == content


def test_exchange_mutation_after_copy_is_detected(
    exchange_context: ExchangeContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, manifest = _exchange_result(
        exchange_context,
        "race",
        changes={"tracked.txt": b"worker change\n"},
    )
    original_copy = exchange_module.copy_verified_regular_file

    def copy_then_mutate(source: Path, destination: Path, **kwargs: object):
        identity = original_copy(source, destination, **kwargs)
        source.write_bytes(source.read_bytes() + b"raced\n")
        return identity

    monkeypatch.setattr(exchange_module, "copy_verified_regular_file", copy_then_mutate)

    with pytest.raises(ExchangeValidationError, match="changed during import"):
        _import(exchange_context, manifest)
    assert (root / "tracked.txt").read_bytes().endswith(b"raced\n")
