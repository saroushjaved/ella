from __future__ import annotations

import hashlib
import os
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from localforge.errors import PathSecurityError
from localforge.repository.exchange import SnapshotEntry, build_snapshot_manifest
from localforge.tools.workspace import (
    manifest_tree_hash,
    require_exact_manifest,
    scan_workspace,
)


NOW = datetime(2026, 9, 20, tzinfo=timezone.utc)


def _entry(path: str, content: bytes) -> SnapshotEntry:
    return SnapshotEntry(
        path=path,
        sha256=hashlib.sha256(content).hexdigest(),
        byte_length=len(content),
    )


def _manifest(root: Path, entries: tuple[SnapshotEntry, ...]):
    return build_snapshot_manifest(
        operation_id=uuid4(),
        project_id=uuid4(),
        task_id=uuid4(),
        attempt_id=uuid4(),
        source_revision="1" * 40,
        root_path=root.resolve(),
        entries=entries,
        created_at=NOW,
    )


def test_workspace_scan_is_canonical_and_matches_manifest(tmp_path: Path) -> None:
    (tmp_path / "z.py").write_bytes(b"z = 1\n")
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "x.py").write_bytes(b"x = 1\n")
    entries = (
        _entry("a/x.py", b"x = 1\n"),
        _entry("z.py", b"z = 1\n"),
    )
    manifest = _manifest(tmp_path, entries)

    first = scan_workspace(tmp_path)
    second = scan_workspace(tmp_path)

    assert tuple(item.path for item in first.files) == ("a/x.py", "z.py")
    assert first == second
    assert first.source_hash == manifest_tree_hash(manifest)
    require_exact_manifest(first, manifest)


def test_workspace_scan_ignores_only_a_well_formed_worktree_pointer(tmp_path: Path) -> None:
    (tmp_path / ".git").write_bytes(b"gitdir: D:/state/common/worktrees/one\n")
    (tmp_path / "file.txt").write_text("ok\n", encoding="utf-8")

    assert tuple(item.path for item in scan_workspace(tmp_path).files) == ("file.txt",)

    (tmp_path / ".git").write_text("not a pointer\n", encoding="utf-8")
    with pytest.raises(PathSecurityError, match="malformed"):
        scan_workspace(tmp_path)

    (tmp_path / ".git").write_bytes(b"gitdir: D:/state/worktree\nsecond-line\n")
    with pytest.raises(PathSecurityError, match="malformed"):
        scan_workspace(tmp_path)

    (tmp_path / ".git").write_bytes(b"gitdir: \n")
    with pytest.raises(PathSecurityError, match="malformed"):
        scan_workspace(tmp_path)


def test_workspace_scan_rejects_hardlinks(tmp_path: Path) -> None:
    original = tmp_path / "one.txt"
    linked = tmp_path / "two.txt"
    original.write_text("same", encoding="utf-8")
    os.link(original, linked)

    with pytest.raises(PathSecurityError, match="hardlinked"):
        scan_workspace(tmp_path)
