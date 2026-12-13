"""Conductor-owned, ID-derived attempt worktrees."""

from __future__ import annotations

import hashlib
import json
import os
import stat
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, TYPE_CHECKING
from uuid import UUID, uuid4

from pydantic import UUID4, model_validator

from localforge.domain._base import AbsolutePath, GitObjectId, SchemaModel, Sha256, UtcDateTime
from localforge.errors import ExchangeValidationError, RepositoryError
from localforge.repository.exchange import ExchangeLimits, GitTreeReader
from localforge.security.paths import inspect_directory, inspect_regular_file

if TYPE_CHECKING:
    from localforge.repository.manager import RepositoryManager


def _marker_hash(document: dict[str, object]) -> str:
    encoded = json.dumps(
        document, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class Workspace(SchemaModel):
    operation_id: UUID4
    project_id: UUID4
    task_id: UUID4
    attempt_id: UUID4
    repository_path: AbsolutePath
    path: AbsolutePath
    marker_path: AbsolutePath
    source_revision: GitObjectId
    marker_hash: Sha256
    created_at: UtcDateTime


class _WorkspaceMarker(SchemaModel):
    operation_id: UUID4
    project_id: UUID4
    task_id: UUID4
    attempt_id: UUID4
    repository_path: AbsolutePath
    path: AbsolutePath
    source_revision: GitObjectId
    materialized: bool
    created_at: UtcDateTime
    marker_hash: Sha256

    @model_validator(mode="after")
    def hash_is_valid(self) -> "_WorkspaceMarker":
        expected = _marker_hash(self.model_dump(mode="json", exclude={"marker_hash"}))
        if self.marker_hash != expected:
            raise ValueError("workspace marker hash does not match its content")
        return self


class WorktreeManager:
    def __init__(
        self,
        manager: "RepositoryManager",
        *,
        limits: ExchangeLimits | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.manager = manager
        self.limits = limits or ExchangeLimits()
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def _now(self) -> datetime:
        value = self._clock()
        if value.tzinfo is None or value.utcoffset() is None:
            raise RepositoryError("worktree clock must return an aware datetime")
        return value.astimezone(timezone.utc)

    @staticmethod
    def _encode_marker(marker: _WorkspaceMarker) -> bytes:
        return (
            json.dumps(
                marker.model_dump(mode="json"),
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
            ).encode("utf-8")
            + b"\n"
        )

    def _replace_marker(
        self, marker_path: Path, marker: _WorkspaceMarker
    ) -> None:
        temporary = marker_path.with_name(
            f".{marker_path.name}.{uuid4().hex}.tmp"
        )
        try:
            with temporary.open("xb") as stream:
                stream.write(self._encode_marker(marker))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, marker_path)
        finally:
            try:
                temporary.unlink()
            except FileNotFoundError:
                pass

    def create(
        self,
        *,
        operation_id: UUID,
        project_id: UUID,
        task_id: UUID,
        attempt_id: UUID,
        base_sha: str,
    ) -> Workspace:
        repository = self.manager.require_admitted()
        self.manager.plumbing(
            repository, ["cat-file", "-e", f"{base_sha}^{{commit}}"]
        )
        path = (
            self.manager.state_root
            / "worktrees"
            / project_id.hex
            / task_id.hex
            / attempt_id.hex
        ).resolve()
        marker_path = (
            self.manager.state_root
            / "worktree-markers"
            / project_id.hex
            / task_id.hex
            / f"{attempt_id.hex}.json"
        ).resolve()
        created_at = self._now()
        base_document: dict[str, object] = {
            "schema_version": 1,
            "operation_id": str(operation_id),
            "project_id": str(project_id),
            "task_id": str(task_id),
            "attempt_id": str(attempt_id),
            "repository_path": str(repository.root),
            "path": str(path),
            "source_revision": base_sha,
            "materialized": False,
            "created_at": created_at.isoformat().replace("+00:00", "Z"),
        }
        marker = _WorkspaceMarker.model_validate_json(
            json.dumps({**base_document, "marker_hash": _marker_hash(base_document)})
        )
        marker_path.parent.mkdir(parents=True, exist_ok=True)
        marker_preexisting = marker_path.exists()
        if marker_preexisting:
            try:
                existing = _WorkspaceMarker.model_validate_json(
                    marker_path.read_text(encoding="utf-8")
                )
            except (OSError, ValueError) as exc:
                raise RepositoryError("workspace ownership marker is invalid") from exc
            requested = marker.model_dump(
                exclude={"materialized", "created_at", "marker_hash"}
            )
            recorded = existing.model_dump(
                exclude={"materialized", "created_at", "marker_hash"}
            )
            if requested != recorded:
                raise RepositoryError("workspace path is owned by another operation")
            marker = existing
        else:
            with marker_path.open("xb") as stream:
                stream.write(self._encode_marker(marker))
                stream.flush()
                os.fsync(stream.fileno())

        recovered_partial = False
        if path.exists():
            inspect_directory(
                path,
                trusted_root=self.manager.state_root / "worktrees",
            )
            worktree_gitfile = path / ".git"
            observed = (
                self.manager.git.run(
                    ["-C", str(path), "rev-parse", "--verify", "HEAD^{commit}"],
                    check=False,
                )
                if worktree_gitfile.is_file()
                else None
            )
            if observed is not None and observed.returncode == 0:
                observed_head = observed.stdout.decode("ascii").strip()
                if observed_head != base_sha:
                    raise RepositoryError(
                        "existing attempt worktree has the wrong source revision"
                    )
            else:
                if not marker_preexisting or marker.materialized:
                    raise RepositoryError(
                        "owned attempt worktree is incomplete or no longer valid"
                    )
                quarantine_parent = (
                    self.manager.state_root
                    / "worktree-quarantine"
                    / project_id.hex
                    / task_id.hex
                )
                quarantine_parent.mkdir(parents=True, exist_ok=True)
                quarantine = quarantine_parent / (
                    f"{attempt_id.hex}.{operation_id.hex}.incomplete"
                )
                if quarantine.exists():
                    raise RepositoryError(
                        "an earlier incomplete worktree is already quarantined"
                    )
                path.rename(quarantine)
                recovered_partial = True

        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            force = ["--force", "--force"] if recovered_partial else []
            self.manager.git.run(
                [
                    "worktree",
                    "add",
                    *force,
                    "--detach",
                    "--no-checkout",
                    "--lock",
                    "--reason",
                    f"localforge-operation-{operation_id.hex}",
                    str(path),
                    base_sha,
                ],
                git_dir=repository.common_dir,
            )
        inspect_directory(path, trusted_root=path)
        observed_head = self.manager.git.run(
            ["-C", str(path), "rev-parse", "--verify", "HEAD^{commit}"]
        ).stdout.decode("ascii").strip()
        if observed_head != base_sha:
            raise RepositoryError("existing attempt worktree has the wrong source revision")
        if not marker.materialized:
            self._materialize(path, base_sha)
            ready_document = {
                **marker.model_dump(mode="json", exclude={"marker_hash"}),
                "materialized": True,
            }
            marker = _WorkspaceMarker.model_validate_json(
                json.dumps(
                    {
                        **ready_document,
                        "marker_hash": _marker_hash(ready_document),
                    }
                )
            )
            self._replace_marker(marker_path, marker)
        return Workspace(
            operation_id=marker.operation_id,
            project_id=marker.project_id,
            task_id=marker.task_id,
            attempt_id=marker.attempt_id,
            repository_path=marker.repository_path,
            path=marker.path,
            marker_path=str(marker_path),
            source_revision=marker.source_revision,
            marker_hash=marker.marker_hash,
            created_at=marker.created_at,
        )

    def _materialize(self, root: Path, source_revision: str) -> None:
        reader = GitTreeReader(self.manager)
        entries = reader.entries(source_revision, limits=self.limits)
        expected = {entry.path for entry in entries}
        actual: set[str] = set()
        for current_text, directory_names, file_names in os.walk(root, followlinks=False):
            current = Path(current_text)
            for name in directory_names:
                inspect_directory(current / name, trusted_root=root)
            for name in file_names:
                relative = (current / name).relative_to(root).as_posix()
                if relative == ".git":
                    continue
                inspect_regular_file(current / name, trusted_root=root)
                actual.add(relative)
        if actual - expected:
            raise RepositoryError("attempt worktree contains unexpected files")
        for entry in entries:
            destination = root.joinpath(*entry.path.split("/"))
            content = reader.blob(entry)
            digest = hashlib.sha256(content).hexdigest()
            if destination.exists():
                identity = inspect_regular_file(destination, trusted_root=root)
                if identity.size != entry.byte_length:
                    raise RepositoryError("attempt worktree file has the wrong length")
                with destination.open("rb") as stream:
                    observed = hashlib.sha256(stream.read()).hexdigest()
                if observed != digest:
                    raise RepositoryError("attempt worktree file differs from its Git blob")
            else:
                destination.parent.mkdir(parents=True, exist_ok=True)
                with destination.open("xb") as stream:
                    stream.write(content)
                    stream.flush()
                    os.fsync(stream.fileno())
            if entry.mode == "100755":
                destination.chmod(destination.stat().st_mode | stat.S_IXUSR)
        if actual and not actual.issubset(expected):
            raise ExchangeValidationError("worktree materialization inventory mismatch")
