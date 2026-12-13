"""Git-free snapshots and fail-closed exchange import validation."""

from __future__ import annotations

import hashlib
import json
import os
import stat
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, Literal, Mapping, TYPE_CHECKING
from uuid import UUID

from pydantic import Field, UUID4, field_validator, model_validator

from localforge.domain._base import (
    AbsolutePath,
    GitObjectId,
    GitRef,
    SchemaModel,
    Sha256,
    UtcDateTime,
)
from localforge.errors import ExchangeValidationError, GitCommandError, PathSecurityError
from localforge.security.paths import (
    FileIdentity,
    _open_readonly_no_follow,
    copy_verified_regular_file,
    inspect_directory,
    inspect_regular_file,
    path_is_within_scope,
    validate_path_set,
    validate_relative_path,
)

if TYPE_CHECKING:
    from localforge.repository.manager import RepositoryManager
    from localforge.repository.worktrees import Workspace


def _document_hash(document: dict[str, object]) -> str:
    encoded = json.dumps(
        document,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class ExchangeLimits(SchemaModel):
    max_files: int = Field(default=10_000, ge=1, le=100_000)
    max_file_bytes: int = Field(default=16 * 1024 * 1024, ge=1)
    max_total_bytes: int = Field(default=256 * 1024 * 1024, ge=1)
    max_manifest_bytes: int = Field(default=4 * 1024 * 1024, ge=1)


class SnapshotEntry(SchemaModel):
    path: str = Field(min_length=1, max_length=4096)
    sha256: Sha256
    byte_length: int = Field(ge=0)
    mode: Literal["100644", "100755"] = "100644"

    @field_validator("path")
    @classmethod
    def secure_path(cls, value: str) -> str:
        return validate_relative_path(value)


class SnapshotManifest(SchemaModel):
    operation_id: UUID4
    project_id: UUID4
    task_id: UUID4
    attempt_id: UUID4
    source_revision: GitObjectId
    root_path: AbsolutePath
    entries: tuple[SnapshotEntry, ...] = Field(max_length=100_000)
    file_count: int = Field(ge=0)
    total_bytes: int = Field(ge=0)
    created_at: UtcDateTime
    manifest_hash: Sha256

    @model_validator(mode="after")
    def manifest_is_canonical(self) -> "SnapshotManifest":
        paths = tuple(entry.path for entry in self.entries)
        validate_path_set(paths)
        if paths != tuple(sorted(paths, key=lambda item: item.encode("utf-8"))):
            raise ValueError("snapshot entries must be sorted by UTF-8 path bytes")
        if self.file_count != len(self.entries):
            raise ValueError("snapshot file_count does not match entries")
        if self.total_bytes != sum(entry.byte_length for entry in self.entries):
            raise ValueError("snapshot total_bytes does not match entries")
        expected = _document_hash(
            self.model_dump(mode="json", exclude={"manifest_hash"})
        )
        if self.manifest_hash != expected:
            raise ValueError("snapshot manifest hash does not match its content")
        return self


class ExchangeManifest(SchemaModel):
    operation_id: UUID4
    project_id: UUID4
    task_id: UUID4
    attempt_id: UUID4
    source_revision: GitObjectId
    source_manifest_hash: Sha256
    exchange_path: AbsolutePath
    frozen: Literal[True]
    entries: tuple[SnapshotEntry, ...] = Field(max_length=100_000)
    file_count: int = Field(ge=0)
    total_bytes: int = Field(ge=0)
    created_at: UtcDateTime
    manifest_hash: Sha256

    @model_validator(mode="after")
    def manifest_is_canonical(self) -> "ExchangeManifest":
        paths = tuple(entry.path for entry in self.entries)
        validate_path_set(paths)
        if paths != tuple(sorted(paths, key=lambda item: item.encode("utf-8"))):
            raise ValueError("exchange entries must be sorted by UTF-8 path bytes")
        if self.file_count != len(self.entries):
            raise ValueError("exchange file_count does not match entries")
        if self.total_bytes != sum(entry.byte_length for entry in self.entries):
            raise ValueError("exchange total_bytes does not match entries")
        expected = _document_hash(
            self.model_dump(mode="json", exclude={"manifest_hash"})
        )
        if self.manifest_hash != expected:
            raise ValueError("exchange manifest hash does not match its content")
        return self


class ImportedTree(SchemaModel):
    operation_id: UUID4
    project_id: UUID4
    task_id: UUID4
    attempt_id: UUID4
    source_revision: GitObjectId
    source_manifest_hash: Sha256
    result_manifest_hash: Sha256
    staging_path: AbsolutePath
    entries: tuple[SnapshotEntry, ...] = Field(max_length=100_000)
    changed_paths: tuple[str, ...] = Field(max_length=100_000)
    deleted_paths: tuple[str, ...] = Field(max_length=100_000)
    imported_at: UtcDateTime

    @field_validator("changed_paths", "deleted_paths")
    @classmethod
    def secure_path_lists(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        validate_path_set(value)
        if value != tuple(sorted(value, key=lambda item: item.encode("utf-8"))):
            raise ValueError("path lists must be canonically sorted")
        return value


class CandidateCommit(SchemaModel):
    operation_id: UUID4
    project_id: UUID4
    task_id: UUID4
    attempt_id: UUID4
    source_revision: GitObjectId
    base_revision: GitObjectId
    source_manifest_hash: Sha256
    result_manifest_hash: Sha256
    commit_sha: GitObjectId
    tree_sha: GitObjectId
    candidate_ref: GitRef
    created_at: UtcDateTime


def build_snapshot_manifest(
    *,
    operation_id: UUID,
    project_id: UUID,
    task_id: UUID,
    attempt_id: UUID,
    source_revision: str,
    root_path: Path,
    entries: Iterable[SnapshotEntry],
    created_at: datetime,
) -> SnapshotManifest:
    ordered = tuple(sorted(entries, key=lambda item: item.path.encode("utf-8")))
    document: dict[str, object] = {
        "schema_version": 1,
        "operation_id": str(operation_id),
        "project_id": str(project_id),
        "task_id": str(task_id),
        "attempt_id": str(attempt_id),
        "source_revision": source_revision,
        "root_path": str(root_path.resolve()),
        "entries": [entry.model_dump(mode="json") for entry in ordered],
        "file_count": len(ordered),
        "total_bytes": sum(entry.byte_length for entry in ordered),
        "created_at": created_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
    return SnapshotManifest.model_validate_json(
        json.dumps({**document, "manifest_hash": _document_hash(document)})
    )


def build_exchange_manifest(
    *,
    operation_id: UUID,
    source: SnapshotManifest,
    exchange_path: Path,
    entries: Iterable[SnapshotEntry],
    created_at: datetime,
) -> ExchangeManifest:
    ordered = tuple(sorted(entries, key=lambda item: item.path.encode("utf-8")))
    document: dict[str, object] = {
        "schema_version": 1,
        "operation_id": str(operation_id),
        "project_id": str(source.project_id),
        "task_id": str(source.task_id),
        "attempt_id": str(source.attempt_id),
        "source_revision": source.source_revision,
        "source_manifest_hash": source.manifest_hash,
        "exchange_path": os.path.abspath(os.fspath(exchange_path)),
        "frozen": True,
        "entries": [entry.model_dump(mode="json") for entry in ordered],
        "file_count": len(ordered),
        "total_bytes": sum(entry.byte_length for entry in ordered),
        "created_at": created_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
    return ExchangeManifest.model_validate_json(
        json.dumps({**document, "manifest_hash": _document_hash(document)})
    )


@dataclass(frozen=True, slots=True)
class GitTreeEntry:
    path: str
    object_id: str
    byte_length: int
    mode: Literal["100644", "100755"]


class GitTreeReader:
    """Read Git objects without checkout filters, hooks, or working-tree config."""

    def __init__(self, manager: "RepositoryManager") -> None:
        self.manager = manager

    def tree_sha(self, treeish: str) -> str:
        repository = self.manager.require_admitted()
        return self.manager.plumbing(
            repository, ["rev-parse", "--verify", f"{treeish}^{{tree}}"]
        ).stdout.decode("ascii").strip()

    def entries(self, treeish: str, *, limits: ExchangeLimits) -> tuple[GitTreeEntry, ...]:
        repository = self.manager.require_admitted()
        result = self.manager.plumbing(
            repository,
            ["ls-tree", "-r", "-z", "--long", "--full-tree", treeish],
        )
        parsed: list[GitTreeEntry] = []
        paths: list[str] = []
        total = 0
        for raw in result.stdout.split(b"\0"):
            if not raw:
                continue
            try:
                metadata, encoded_path = raw.split(b"\t", 1)
                mode, kind, object_id, encoded_size = metadata.split()
                path = encoded_path.decode("utf-8", errors="strict")
                mode_text = mode.decode("ascii")
                kind_text = kind.decode("ascii")
                object_text = object_id.decode("ascii")
                size = int(encoded_size)
            except (ValueError, UnicodeDecodeError) as exc:
                raise ExchangeValidationError("Git tree contains an invalid entry") from exc
            validate_relative_path(path)
            if kind_text != "blob" or mode_text not in {"100644", "100755"}:
                raise ExchangeValidationError(
                    f"Git symlinks, gitlinks, and nonregular entries are forbidden: {path}"
                )
            if size < 0 or size > limits.max_file_bytes:
                raise ExchangeValidationError(f"Git blob exceeds the per-file limit: {path}")
            total += size
            if total > limits.max_total_bytes:
                raise ExchangeValidationError("Git tree exceeds the aggregate byte limit")
            paths.append(path)
            parsed.append(
                GitTreeEntry(path, object_text, size, mode_text)  # type: ignore[arg-type]
            )
            if len(parsed) > limits.max_files:
                raise ExchangeValidationError("Git tree exceeds the file-count limit")
        validate_path_set(paths)
        parsed.sort(key=lambda item: item.path.encode("utf-8"))
        return tuple(parsed)

    def blob(self, entry: GitTreeEntry) -> bytes:
        repository = self.manager.require_admitted()
        result = self.manager.plumbing(
            repository, ["cat-file", "blob", entry.object_id]
        )
        if len(result.stdout) != entry.byte_length:
            raise ExchangeValidationError(f"Git blob length changed: {entry.path}")
        return result.stdout


@dataclass(frozen=True, slots=True)
class _Inventory:
    files: dict[str, FileIdentity]
    directories: dict[str, FileIdentity]


@dataclass(frozen=True, slots=True)
class _WorktreeAdmin:
    pointer: FileIdentity
    target: Path
    backlink: FileIdentity
    head: FileIdentity
    common_directory: FileIdentity


@dataclass(frozen=True, slots=True)
class _WorktreeInventory:
    files: dict[str, FileIdentity]
    directories: dict[str, FileIdentity]
    modes: dict[str, Literal["100644", "100755"]]
    admin: _WorktreeAdmin


def _expected_directories(paths: Iterable[str]) -> set[str]:
    return {
        "/".join(path.split("/")[:length])
        for path in paths
        for length in range(1, len(path.split("/")))
    }


def _inventory(
    root: Path,
    *,
    limits: ExchangeLimits,
    expected_files: Iterable[str] | None = None,
) -> _Inventory:
    """Bound and validate a physical tree while it is enumerated.

    When a manifest supplies ``expected_files``, unexpected files and empty or
    otherwise unexpected directories are rejected before they can accumulate in
    memory. Missing expected paths remain a caller-level exactness check so an
    interrupted conductor-owned staging copy can be resumed safely.
    """

    inspect_directory(root, trusted_root=root)
    expected = (
        set(validate_path_set(expected_files))
        if expected_files is not None
        else None
    )
    expected_directories = _expected_directories(expected or ())
    files: dict[str, FileIdentity] = {}
    directories: dict[str, FileIdentity] = {
        "": inspect_directory(root, trusted_root=root)
    }
    seen_paths: list[str] = []
    total_bytes = 0
    pending: list[tuple[Path, str]] = [(root, "")]
    while pending:
        current, current_relative = pending.pop()
        inspect_directory(current, trusted_root=root)
        try:
            stream = os.scandir(current)
        except OSError as exc:
            raise PathSecurityError(f"could not enumerate physical tree: {exc}") from exc
        with stream:
            for item in stream:
                relative = f"{current_relative}/{item.name}" if current_relative else item.name
                relative = validate_relative_path(relative)
                path = current / item.name
                try:
                    is_directory = item.is_dir(follow_symlinks=False)
                except OSError as exc:
                    raise PathSecurityError(
                        f"could not classify physical tree entry {path}: {exc}"
                    ) from exc
                if is_directory:
                    if expected is not None and relative not in expected_directories:
                        raise ExchangeValidationError(
                            "physical exchange inventory contains an unexpected "
                            f"directory: {relative}"
                        )
                    directories[relative] = inspect_directory(path, trusted_root=root)
                    seen_paths.append(relative)
                    if len(directories) - 1 > limits.max_files:
                        raise ExchangeValidationError(
                            "physical tree exceeds the directory-count limit"
                        )
                    pending.append((path, relative))
                    continue
                if expected is not None and relative not in expected:
                    raise ExchangeValidationError(
                        f"physical exchange inventory contains an unexpected file: {relative}"
                    )
                identity = inspect_regular_file(path, trusted_root=root)
                if identity.size > limits.max_file_bytes:
                    raise ExchangeValidationError(
                        f"physical tree file exceeds the per-file limit: {relative}"
                    )
                total_bytes += identity.size
                if total_bytes > limits.max_total_bytes:
                    raise ExchangeValidationError(
                        "physical tree exceeds the aggregate byte limit"
                    )
                files[relative] = identity
                seen_paths.append(relative)
                if len(files) > limits.max_files:
                    raise ExchangeValidationError(
                        "physical tree exceeds the file-count limit"
                    )
    validate_path_set(seen_paths, allow_ancestors=True)
    return _Inventory(files, directories)


def _hash_file(path: Path, *, trusted_root: Path | None = None) -> str:
    digest = hashlib.sha256()
    with _open_readonly_no_follow(path, trusted_root=trusted_root) as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _absolute_without_resolution(path: Path) -> Path:
    return Path(os.path.abspath(os.fspath(path)))


def _same_path(left: Path, right: Path) -> bool:
    return os.path.normcase(str(_absolute_without_resolution(left))) == os.path.normcase(
        str(_absolute_without_resolution(right))
    )


def _read_small_stable_file(
    path: Path, *, trusted_root: Path, maximum_bytes: int = 64 * 1024
) -> tuple[bytes, FileIdentity]:
    before = inspect_regular_file(path, trusted_root=trusted_root)
    if before.size > maximum_bytes:
        raise ExchangeValidationError(f"administrative file is unexpectedly large: {path}")
    with _open_readonly_no_follow(path, trusted_root=trusted_root) as stream:
        content = stream.read(maximum_bytes + 1)
    if len(content) > maximum_bytes:
        raise ExchangeValidationError(f"administrative file is unexpectedly large: {path}")
    after = inspect_regular_file(path, trusted_root=trusted_root)
    if after != before:
        raise ExchangeValidationError(f"administrative file changed during export: {path}")
    return content, before


def _single_git_path_line(content: bytes, *, prefix: bytes | None = None) -> str:
    if b"\x00" in content or not content.endswith(b"\n"):
        raise ExchangeValidationError("Git worktree administrative file is malformed")
    lines = content.splitlines()
    if len(lines) != 1:
        raise ExchangeValidationError("Git worktree administrative file is malformed")
    value = lines[0]
    if prefix is not None:
        if not value.startswith(prefix):
            raise ExchangeValidationError("Git worktree pointer is malformed")
        value = value[len(prefix) :]
    if not value:
        raise ExchangeValidationError("Git worktree administrative path is empty")
    try:
        return value.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise ExchangeValidationError(
            "Git worktree administrative path is not UTF-8"
        ) from exc


def _administrative_target(base: Path, value: str) -> Path:
    candidate = Path(value)
    if not candidate.is_absolute():
        candidate = base / candidate
    return _absolute_without_resolution(candidate)


def _validate_worktree_admin(
    root: Path, *, common_dir: Path, source_revision: str
) -> _WorktreeAdmin:
    """Accept only the registered, detached worktree's top-level .git file."""

    pointer_path = root / ".git"
    pointer_content, pointer = _read_small_stable_file(
        pointer_path, trusted_root=root
    )
    target_text = _single_git_path_line(pointer_content, prefix=b"gitdir: ")
    target = _administrative_target(root, target_text)
    registrations = _absolute_without_resolution(common_dir / "worktrees")
    if not _same_path(target.parent, registrations):
        raise ExchangeValidationError(
            "attempt .git file does not point to registered worktree metadata"
        )
    inspect_directory(registrations, trusted_root=registrations)
    inspect_directory(target, trusted_root=registrations)

    backlink_content, backlink = _read_small_stable_file(
        target / "gitdir", trusted_root=registrations
    )
    backlink_text = _single_git_path_line(backlink_content)
    backlink_target = _administrative_target(target, backlink_text)
    if not _same_path(backlink_target, pointer_path):
        raise ExchangeValidationError("Git worktree metadata does not point back to the attempt")

    head_content, head = _read_small_stable_file(
        target / "HEAD", trusted_root=registrations
    )
    try:
        head_revision = head_content.decode("ascii", errors="strict").strip()
    except UnicodeDecodeError as exc:
        raise ExchangeValidationError("Git worktree HEAD is malformed") from exc
    if head_revision != source_revision:
        raise ExchangeValidationError("attempt worktree HEAD changed from its source revision")

    common_content, common_directory = _read_small_stable_file(
        target / "commondir", trusted_root=registrations
    )
    common_text = _single_git_path_line(common_content)
    observed_common = _administrative_target(target, common_text)
    if not _same_path(observed_common, common_dir):
        raise ExchangeValidationError("Git worktree metadata uses another common directory")
    return _WorktreeAdmin(
        pointer=pointer,
        target=target,
        backlink=backlink,
        head=head,
        common_directory=common_directory,
    )


def _worktree_inventory(
    root: Path,
    *,
    common_dir: Path,
    source_revision: str,
    source_modes: Mapping[str, Literal["100644", "100755"]],
    limits: ExchangeLimits,
) -> _WorktreeInventory:
    inspect_directory(root, trusted_root=root)
    admin = _validate_worktree_admin(
        root, common_dir=common_dir, source_revision=source_revision
    )
    files: dict[str, FileIdentity] = {}
    directories: dict[str, FileIdentity] = {
        "": inspect_directory(root, trusted_root=root)
    }
    modes: dict[str, Literal["100644", "100755"]] = {}
    seen_paths: list[str] = []
    total_bytes = 0

    pending: list[tuple[Path, str]] = [(root, "")]
    while pending:
        current, current_relative = pending.pop()
        inspect_directory(current, trusted_root=root)
        try:
            stream = os.scandir(current)
        except OSError as exc:
            raise PathSecurityError(
                f"could not enumerate attempt worktree: {exc}"
            ) from exc
        with stream:
            for item in stream:
                relative = (
                    f"{current_relative}/{item.name}"
                    if current_relative
                    else item.name
                )
                path = current / item.name
                if current == root and relative == ".git":
                    if inspect_regular_file(path, trusted_root=root) != admin.pointer:
                        raise ExchangeValidationError(
                            "attempt .git file changed during export"
                        )
                    continue
                relative = validate_relative_path(relative)
                try:
                    is_directory = item.is_dir(follow_symlinks=False)
                except OSError as exc:
                    raise PathSecurityError(
                        f"could not classify attempt worktree entry {path}: {exc}"
                    ) from exc
                if is_directory:
                    directories[relative] = inspect_directory(path, trusted_root=root)
                    seen_paths.append(relative)
                    if len(directories) - 1 > limits.max_files:
                        raise ExchangeValidationError(
                            "attempt worktree exceeds the directory-count limit"
                        )
                    pending.append((path, relative))
                    continue
                identity = inspect_regular_file(path, trusted_root=root)
                if identity.size > limits.max_file_bytes:
                    raise ExchangeValidationError(
                        f"attempt worktree file exceeds the per-file limit: {relative}"
                    )
                total_bytes += identity.size
                if total_bytes > limits.max_total_bytes:
                    raise ExchangeValidationError(
                        "attempt worktree exceeds the aggregate byte limit"
                    )
                files[relative] = identity
                modes[relative] = source_modes.get(relative, "100644")
                seen_paths.append(relative)
                if len(files) > limits.max_files:
                    raise ExchangeValidationError(
                        "attempt worktree exceeds the file-count limit"
                    )
    validate_path_set(seen_paths, allow_ancestors=True)
    return _WorktreeInventory(files, directories, modes, admin)


def _is_lexically_within(path: Path, root: Path) -> bool:
    try:
        common = os.path.commonpath((os.fspath(path), os.fspath(root)))
    except ValueError:
        return False
    return os.path.normcase(common) == os.path.normcase(os.fspath(root))


class ExchangeValidator:
    def __init__(
        self,
        manager: "RepositoryManager",
        *,
        limits: ExchangeLimits | None = None,
        allowed_exchange_roots: Iterable[Path] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.manager = manager
        self.limits = limits or ExchangeLimits()
        roots = tuple(allowed_exchange_roots or (manager.state_root / "exchange-results",))
        self.allowed_exchange_roots = tuple(
            Path(os.path.abspath(os.fspath(root))) for root in roots
        )
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def _now(self) -> datetime:
        value = self._clock()
        if value.tzinfo is None or value.utcoffset() is None:
            raise ExchangeValidationError("exchange clock must return an aware datetime")
        return value.astimezone(timezone.utc)

    def export_snapshot(self, workspace: "Workspace") -> SnapshotManifest:
        repository = self.manager.require_admitted()
        if Path(workspace.repository_path).resolve() != repository.root:
            raise ExchangeValidationError("workspace belongs to another repository")
        workspace_root = _absolute_without_resolution(Path(workspace.path))
        expected_workspace_root = _absolute_without_resolution(
            self.manager.state_root
            / "worktrees"
            / workspace.project_id.hex
            / workspace.task_id.hex
            / workspace.attempt_id.hex
        )
        if not _same_path(workspace_root, expected_workspace_root):
            raise ExchangeValidationError("workspace path is not ID-derived")
        source_modes = {
            entry.path: entry.mode
            for entry in GitTreeReader(self.manager).entries(
                workspace.source_revision, limits=self.limits
            )
        }
        source_inventory = _worktree_inventory(
            workspace_root,
            common_dir=repository.common_dir,
            source_revision=workspace.source_revision,
            source_modes=source_modes,
            limits=self.limits,
        )
        base = (
            self.manager.state_root
            / "exchanges"
            / workspace.project_id.hex
            / workspace.task_id.hex
            / workspace.attempt_id.hex
            / workspace.operation_id.hex
        )
        root = base / "source"
        base.mkdir(parents=True, exist_ok=True)
        if root.exists():
            inspect_directory(root)
        else:
            root.mkdir()
        expected_paths = set(source_inventory.files)
        expected_directories = _expected_directories(expected_paths)
        existing = _inventory(
            root, limits=self.limits, expected_files=expected_paths
        )
        extras = set(existing.files) - expected_paths
        extra_directories = set(existing.directories) - {""} - expected_directories
        if extras or extra_directories:
            raise ExchangeValidationError("snapshot directory contains unexpected paths")
        manifest_entries: list[SnapshotEntry] = []
        for path in sorted(expected_paths, key=lambda item: item.encode("utf-8")):
            source_path = workspace_root.joinpath(*path.split("/"))
            source_identity = source_inventory.files[path]
            digest = _hash_file(source_path, trusted_root=workspace_root)
            if inspect_regular_file(source_path, trusted_root=workspace_root) != source_identity:
                raise ExchangeValidationError(
                    f"attempt worktree file changed during export: {path}"
                )
            destination = root.joinpath(*path.split("/"))
            if destination.exists():
                identity = inspect_regular_file(destination, trusted_root=root)
                if identity.size != source_identity.size or _hash_file(
                    destination, trusted_root=root
                ) != digest:
                    raise ExchangeValidationError(
                        "existing snapshot does not match attempt worktree"
                    )
            else:
                copy_verified_regular_file(
                    source_path,
                    destination,
                    expected_size=source_identity.size,
                    expected_sha256=digest,
                    trusted_root=workspace_root,
                    destination_root=root,
                )
            mode = source_inventory.modes[path]
            if mode == "100755":
                destination.chmod(destination.stat().st_mode | stat.S_IXUSR)
            manifest_entries.append(
                SnapshotEntry(
                    path=path,
                    sha256=digest,
                    byte_length=source_identity.size,
                    mode=mode,
                )
            )
        if (
            _worktree_inventory(
                workspace_root,
                common_dir=repository.common_dir,
                source_revision=workspace.source_revision,
                source_modes=source_modes,
                limits=self.limits,
            )
            != source_inventory
        ):
            raise ExchangeValidationError("attempt worktree changed during export")
        final_inventory = _inventory(
            root, limits=self.limits, expected_files=expected_paths
        )
        if set(final_inventory.files) != expected_paths:
            raise ExchangeValidationError(
                "snapshot inventory does not match attempt worktree"
            )
        if set(final_inventory.directories) - {""} != expected_directories:
            raise ExchangeValidationError(
                "snapshot directory inventory does not match attempt worktree"
            )
        by_path = {entry.path: entry for entry in manifest_entries}
        for path, identity in final_inventory.files.items():
            entry = by_path[path]
            if identity.size != entry.byte_length or _hash_file(
                root.joinpath(*path.split("/")), trusted_root=root
            ) != entry.sha256:
                raise ExchangeValidationError(
                    "snapshot content changed before manifest creation"
                )
        manifest = build_snapshot_manifest(
            operation_id=workspace.operation_id,
            project_id=workspace.project_id,
            task_id=workspace.task_id,
            attempt_id=workspace.attempt_id,
            source_revision=workspace.source_revision,
            root_path=root,
            entries=manifest_entries,
            created_at=workspace.created_at,
        )
        encoded = json.dumps(
            manifest.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8") + b"\n"
        if len(encoded) > self.limits.max_manifest_bytes:
            raise ExchangeValidationError("snapshot manifest exceeds its byte limit")
        manifest_path = base / "snapshot.json"
        if manifest_path.exists():
            if manifest_path.read_bytes() != encoded:
                raise ExchangeValidationError("existing snapshot manifest does not match")
        else:
            with manifest_path.open("xb") as stream:
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
        return manifest

    def import_changes(
        self,
        exchange: ExchangeManifest,
        *,
        source: SnapshotManifest,
        write_scope: Iterable[str],
    ) -> ImportedTree:
        self._validate_exchange_identity(exchange, source)
        scopes = validate_path_set(write_scope, allow_ancestors=True)
        if not scopes:
            raise ExchangeValidationError("write scope must not be empty")
        self._enforce_limits(exchange)
        root = Path(os.path.abspath(os.fspath(exchange.exchange_path)))
        allowed_root = next(
            (
                allowed
                for allowed in self.allowed_exchange_roots
                if _is_lexically_within(root, allowed)
            ),
            None,
        )
        if allowed_root is None:
            raise PathSecurityError("exchange path is outside every registered exchange root")
        inspect_directory(root, trusted_root=allowed_root)
        declared = {entry.path: entry for entry in exchange.entries}
        before = _inventory(
            root, limits=self.limits, expected_files=declared
        )
        if set(before.files) != set(declared):
            raise ExchangeValidationError("physical exchange inventory does not match manifest")
        source_entries = {entry.path: entry for entry in source.entries}
        changed = tuple(
            sorted(
                (
                    path
                    for path, entry in declared.items()
                    if source_entries.get(path) != entry
                ),
                key=lambda item: item.encode("utf-8"),
            )
        )
        deleted = tuple(
            sorted(set(source_entries) - set(declared), key=lambda item: item.encode("utf-8"))
        )
        for path in (*changed, *deleted):
            if not path_is_within_scope(path, scopes):
                raise ExchangeValidationError(f"change is outside the task write scope: {path}")

        staging = (
            self.manager.state_root
            / "staging"
            / exchange.project_id.hex
            / exchange.task_id.hex
            / exchange.attempt_id.hex
            / exchange.operation_id.hex
        )
        staging.mkdir(parents=True, exist_ok=True)
        initial_staging = _inventory(
            staging, limits=self.limits, expected_files=declared
        )
        if set(initial_staging.files) - set(declared):
            raise ExchangeValidationError("staging directory contains unexpected files")
        for path, entry in declared.items():
            source_path = root.joinpath(*path.split("/"))
            destination = staging.joinpath(*path.split("/"))
            if destination.exists():
                source_identity = inspect_regular_file(source_path, trusted_root=root)
                if source_identity.size != entry.byte_length:
                    raise ExchangeValidationError(
                        "exchange file length does not match manifest"
                    )
                if _hash_file(source_path, trusted_root=root) != entry.sha256:
                    raise ExchangeValidationError(
                        "exchange file hash does not match manifest"
                    )
                if (
                    inspect_regular_file(source_path, trusted_root=root)
                    != source_identity
                ):
                    raise ExchangeValidationError(
                        "exchange file identity changed during import"
                    )
                identity = inspect_regular_file(destination, trusted_root=staging)
                if identity.size != entry.byte_length or _hash_file(destination, trusted_root=staging) != entry.sha256:
                    raise ExchangeValidationError("existing staged file does not match manifest")
            else:
                copy_verified_regular_file(
                    source_path,
                    destination,
                    expected_size=entry.byte_length,
                    expected_sha256=entry.sha256,
                    trusted_root=root,
                    destination_root=staging,
                )
            if entry.mode == "100755":
                destination.chmod(destination.stat().st_mode | stat.S_IXUSR)

        after = _inventory(
            root, limits=self.limits, expected_files=declared
        )
        if after != before:
            raise ExchangeValidationError("exchange directory changed during import")
        staged = _inventory(
            staging, limits=self.limits, expected_files=declared
        )
        if set(staged.files) != set(declared):
            raise ExchangeValidationError("staged inventory does not match manifest")
        for path, entry in declared.items():
            identity = staged.files[path]
            if identity.size != entry.byte_length or _hash_file(staging.joinpath(*path.split("/")), trusted_root=staging) != entry.sha256:
                raise ExchangeValidationError("staged content does not match manifest")
        return ImportedTree(
            operation_id=exchange.operation_id,
            project_id=exchange.project_id,
            task_id=exchange.task_id,
            attempt_id=exchange.attempt_id,
            source_revision=exchange.source_revision,
            source_manifest_hash=exchange.source_manifest_hash,
            result_manifest_hash=exchange.manifest_hash,
            staging_path=str(staging.resolve()),
            entries=exchange.entries,
            changed_paths=changed,
            deleted_paths=deleted,
            imported_at=self._now(),
        )

    def _validate_exchange_identity(
        self, exchange: ExchangeManifest, source: SnapshotManifest
    ) -> None:
        if (
            exchange.project_id,
            exchange.task_id,
            exchange.attempt_id,
            exchange.source_revision,
            exchange.source_manifest_hash,
        ) != (
            source.project_id,
            source.task_id,
            source.attempt_id,
            source.source_revision,
            source.manifest_hash,
        ):
            raise ExchangeValidationError("exchange provenance does not match the source snapshot")

    def _enforce_limits(self, exchange: ExchangeManifest) -> None:
        encoded = json.dumps(
            exchange.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        if len(encoded) > self.limits.max_manifest_bytes:
            raise ExchangeValidationError("exchange manifest exceeds its byte limit")
        if exchange.file_count > self.limits.max_files:
            raise ExchangeValidationError("exchange exceeds the file-count limit")
        if exchange.total_bytes > self.limits.max_total_bytes:
            raise ExchangeValidationError("exchange exceeds the aggregate byte limit")
        if any(entry.byte_length > self.limits.max_file_bytes for entry in exchange.entries):
            raise ExchangeValidationError("exchange exceeds the per-file byte limit")


class CandidateBuilder:
    """Create an exact complete-tree commit with the task's original base as sole parent."""

    def __init__(self, manager: "RepositoryManager") -> None:
        self.manager = manager

    def create(
        self,
        imported: ImportedTree,
        *,
        operation_id: UUID,
        task_base_sha: str,
    ) -> CandidateCommit:
        repository = self.manager.require_admitted()
        self.manager.plumbing(
            repository, ["cat-file", "-e", f"{task_base_sha}^{{commit}}"]
        )
        staging = Path(imported.staging_path).resolve()
        declared = {entry.path: entry for entry in imported.entries}
        inventory = _inventory(
            staging, limits=ExchangeLimits(), expected_files=declared
        )
        if set(inventory.files) != set(declared):
            raise ExchangeValidationError("staged tree inventory changed before candidate creation")
        index_file = (
            self.manager.state_root / "git-indexes" / f"{operation_id.hex}.index"
        ).resolve()
        index_file.parent.mkdir(parents=True, exist_ok=True)
        if index_file.exists():
            inspect_regular_file(index_file)
        self.manager.plumbing(
            repository,
            ["read-tree", "--empty"],
            index_file=index_file,
        )
        expected_by_path: dict[str, SnapshotEntry] = {}
        for entry in imported.entries:
            path = staging.joinpath(*entry.path.split("/"))
            identity = inspect_regular_file(path, trusted_root=staging)
            if identity.size != entry.byte_length:
                raise ExchangeValidationError("staged file length changed before candidate creation")
            from localforge.security.paths import _open_readonly_no_follow

            with _open_readonly_no_follow(path, trusted_root=staging) as stream:
                content = stream.read()
            if hashlib.sha256(content).hexdigest() != entry.sha256:
                raise ExchangeValidationError("staged file hash changed before candidate creation")
            object_id = self.manager.plumbing(
                repository,
                ["hash-object", "-w", "--no-filters", "--stdin"],
                input_bytes=content,
            ).stdout.decode("ascii").strip()
            self.manager.plumbing(
                repository,
                ["update-index", "--add", "--cacheinfo", f"{entry.mode},{object_id},{entry.path}"],
                index_file=index_file,
            )
            expected_by_path[entry.path] = entry
        tree_sha = self.manager.plumbing(
            repository, ["write-tree"], index_file=index_file
        ).stdout.decode("ascii").strip()
        self._verify_tree(tree_sha, expected_by_path)
        candidate_ref = (
            f"refs/localforge/candidates/{imported.project_id.hex}/"
            f"{imported.task_id.hex}/{imported.attempt_id.hex}"
        )
        existing = self.manager.read_ref(candidate_ref)
        if existing is not None:
            self._verify_commit(existing, tree_sha=tree_sha, parent_sha=task_base_sha)
            commit_sha = existing
        else:
            message = (
                "LocalForge candidate\n\n"
                f"project {imported.project_id.hex}\n"
                f"task {imported.task_id.hex}\n"
                f"attempt {imported.attempt_id.hex}\n"
                f"operation {operation_id.hex}\n"
            ).encode("ascii")
            commit_sha = self.manager.plumbing(
                repository,
                ["commit-tree", tree_sha, "-p", task_base_sha],
                input_bytes=message,
                environment=self.manager.identity_environment_at(imported.imported_at),
            ).stdout.decode("ascii").strip()
            try:
                self.manager.update_ref(
                    candidate_ref,
                    commit_sha,
                    repository.zero_oid,
                    message=f"localforge: candidate {operation_id.hex}",
                )
            except GitCommandError:
                raced = self.manager.read_ref(candidate_ref)
                if raced is None:
                    raise
                self._verify_commit(raced, tree_sha=tree_sha, parent_sha=task_base_sha)
                commit_sha = raced
        return CandidateCommit(
            operation_id=operation_id,
            project_id=imported.project_id,
            task_id=imported.task_id,
            attempt_id=imported.attempt_id,
            source_revision=imported.source_revision,
            base_revision=task_base_sha,
            source_manifest_hash=imported.source_manifest_hash,
            result_manifest_hash=imported.result_manifest_hash,
            commit_sha=commit_sha,
            tree_sha=tree_sha,
            candidate_ref=candidate_ref,
            created_at=imported.imported_at,
        )

    def _verify_tree(
        self, tree_sha: str, expected: dict[str, SnapshotEntry]
    ) -> None:
        reader = GitTreeReader(self.manager)
        entries = reader.entries(tree_sha, limits=ExchangeLimits())
        if {entry.path for entry in entries} != set(expected):
            raise ExchangeValidationError("candidate Git tree has the wrong file set")
        for entry in entries:
            expected_entry = expected[entry.path]
            content = reader.blob(entry)
            if (
                entry.mode != expected_entry.mode
                or len(content) != expected_entry.byte_length
                or hashlib.sha256(content).hexdigest() != expected_entry.sha256
            ):
                raise ExchangeValidationError("candidate Git tree differs from staged manifest")

    def _verify_commit(self, commit_sha: str, *, tree_sha: str, parent_sha: str) -> None:
        repository = self.manager.require_admitted()
        line = self.manager.plumbing(
            repository, ["rev-list", "--parents", "-n", "1", commit_sha]
        ).stdout.decode("ascii").strip().split()
        if line != [commit_sha, parent_sha]:
            raise ExchangeValidationError("candidate ref has an unexpected parent")
        actual_tree = GitTreeReader(self.manager).tree_sha(commit_sha)
        if actual_tree != tree_sha:
            raise ExchangeValidationError("candidate ref has an unexpected tree")
