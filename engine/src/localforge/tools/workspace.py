"""Deterministic, Git-free views of an attempt workspace."""

from __future__ import annotations

import hashlib
import json
import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping

from localforge.errors import PathSecurityError, ToolPolicyError
from localforge.repository.exchange import SnapshotEntry, SnapshotManifest
from localforge.security.paths import (
    FileIdentity,
    inspect_directory,
    inspect_regular_file,
    read_verified_regular_file,
    validate_path_set,
    validate_relative_path,
)


@dataclass(frozen=True, slots=True)
class WorkspaceLimits:
    max_files: int = 10_000
    max_file_bytes: int = 16 * 1024 * 1024
    max_total_bytes: int = 256 * 1024 * 1024

    def __post_init__(self) -> None:
        if self.max_files < 1 or self.max_file_bytes < 1 or self.max_total_bytes < 1:
            raise ValueError("workspace limits must be positive")


@dataclass(frozen=True, slots=True)
class WorkspaceFile:
    path: str
    sha256: str
    byte_length: int
    mode: str


@dataclass(frozen=True, slots=True)
class WorkspaceTree:
    files: tuple[WorkspaceFile, ...]
    source_hash: str
    total_bytes: int

    def by_path(self) -> dict[str, WorkspaceFile]:
        return {entry.path: entry for entry in self.files}


def _tree_document(entries: Iterable[WorkspaceFile | SnapshotEntry]) -> list[dict[str, object]]:
    return [
        {
            "path": entry.path,
            "sha256": entry.sha256,
            "byte_length": entry.byte_length,
            "mode": entry.mode,
        }
        for entry in sorted(entries, key=lambda item: item.path.encode("utf-8"))
    ]


def source_tree_hash(entries: Iterable[WorkspaceFile | SnapshotEntry]) -> str:
    encoded = json.dumps(
        _tree_document(entries),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def manifest_tree_hash(manifest: SnapshotManifest) -> str:
    return source_tree_hash(manifest.entries)


def workspace_path(root: Path, relative_path: str) -> Path:
    safe = validate_relative_path(relative_path)
    return root.joinpath(*safe.split("/"))


def scan_workspace(
    root: Path,
    *,
    limits: WorkspaceLimits | None = None,
    allow_worktree_git_pointer: bool = True,
    excluded_files: Mapping[str, FileIdentity] | None = None,
) -> WorkspaceTree:
    """Hash every regular workspace file without following filesystem aliases.

    A real attempt worktree has one conductor-owned top-level ``.git`` pointer.
    It is deliberately invisible to workers.  Every other path is subjected to
    the shared M3 Windows path policy.
    """

    policy = limits or WorkspaceLimits()
    root = Path(os.path.abspath(os.fspath(root)))
    inspect_directory(root, trusted_root=root)
    files: list[WorkspaceFile] = []
    paths: list[str] = []
    exclusions = dict(excluded_files or {})
    excluded_seen: set[str] = set()
    total = 0
    pending: list[tuple[Path, str]] = [(root, "")]

    while pending:
        directory, prefix = pending.pop()
        inspect_directory(directory, trusted_root=root)
        try:
            children = sorted(
                os.scandir(directory), key=lambda item: item.name.encode("utf-8")
            )
        except OSError as exc:
            raise PathSecurityError(f"could not enumerate workspace directory: {exc}") from exc
        for child in reversed(children):
            if not prefix and child.name == ".git" and allow_worktree_git_pointer:
                # The pointer belongs to RepositoryManager and is never exposed.
                pointer = Path(child.path)
                inspect_regular_file(pointer, trusted_root=root)
                data, _, _ = read_verified_regular_file(
                    pointer, trusted_root=root, max_bytes=4096
                )
                if (
                    not data.startswith(b"gitdir: ")
                    or data.count(b"\n") != 1
                    or not data.endswith(b"\n")
                    or not data[len(b"gitdir: ") : -1]
                    or b"\x00" in data
                    or b"\r" in data
                ):
                    raise PathSecurityError("attempt worktree Git pointer is malformed")
                continue
            relative = f"{prefix}/{child.name}" if prefix else child.name
            safe = validate_relative_path(relative)
            path = Path(child.path)
            owned_exclusion = exclusions.get(safe)
            if owned_exclusion is not None:
                observed_exclusion = inspect_regular_file(path, trusted_root=root)
                if observed_exclusion != owned_exclusion:
                    raise PathSecurityError(
                        f"excluded conductor file changed identity: {safe}"
                    )
                excluded_seen.add(safe)
                continue
            try:
                details = path.lstat()
            except OSError as exc:
                raise PathSecurityError(f"could not inspect workspace path {safe}: {exc}") from exc
            if stat.S_ISDIR(details.st_mode):
                inspect_directory(path, trusted_root=root)
                pending.append((path, safe))
                continue
            inspect_regular_file(path, trusted_root=root)
            if details.st_size > policy.max_file_bytes:
                raise ToolPolicyError(f"workspace file exceeds the per-file limit: {safe}")
            data, opened, digest = read_verified_regular_file(
                path, trusted_root=root, max_bytes=policy.max_file_bytes
            )
            if len(data) != opened.size:
                raise PathSecurityError(f"workspace file size changed during scan: {safe}")
            total += len(data)
            if total > policy.max_total_bytes:
                raise ToolPolicyError("workspace exceeds the aggregate byte limit")
            paths.append(safe)
            files.append(
                WorkspaceFile(
                    path=safe,
                    sha256=digest,
                    byte_length=len(data),
                    mode="100755" if opened.mode & stat.S_IXUSR else "100644",
                )
            )
            if len(files) > policy.max_files:
                raise ToolPolicyError("workspace exceeds the file-count limit")

    if excluded_seen != set(exclusions):
        raise PathSecurityError("an excluded conductor file is missing")
    validate_path_set(paths)
    files.sort(key=lambda item: item.path.encode("utf-8"))
    return WorkspaceTree(
        files=tuple(files),
        source_hash=source_tree_hash(files),
        total_bytes=total,
    )


def require_exact_manifest(tree: WorkspaceTree, manifest: SnapshotManifest) -> None:
    expected = _tree_document(manifest.entries)
    observed = _tree_document(tree.files)
    if observed != expected:
        raise ToolPolicyError("workspace content does not match its source manifest")
