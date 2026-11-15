"""Scope-checked, preimage-bound structured patch application."""

from __future__ import annotations

import ast
import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from localforge.errors import (
    ExistingPatchTargetError,
    PatchApplyError,
    SelfImportPatchError,
    StaleSourceError,
    UnchangedPatchError,
)
from localforge.security.paths import (
    FileIdentity,
    _pin_ancestor_directories,
    inspect_directory,
    inspect_regular_file,
    path_is_within_scope,
    read_verified_regular_file,
)
from localforge.tools.contracts import ApplyPatchArguments, PatchEdit, ToolSession
from localforge.tools.workspace import scan_workspace, workspace_path


@dataclass(frozen=True, slots=True)
class PatchOutcome:
    source_hash: str
    created_paths: tuple[str, ...]
    updated_paths: tuple[str, ...]
    deleted_paths: tuple[str, ...]

    def as_json(self) -> dict[str, object]:
        return {
            "source_hash": self.source_hash,
            "created_paths": list(self.created_paths),
            "updated_paths": list(self.updated_paths),
            "deleted_paths": list(self.deleted_paths),
        }


@dataclass(slots=True)
class _PreparedEdit:
    edit: PatchEdit
    target: Path
    original_identity: FileIdentity | None
    original_mode: int | None
    original_data: bytes | None = None
    temporary: Path | None = None
    temporary_identity: FileIdentity | None = None
    backup: Path | None = None
    backup_verified: bool = False
    replacement_identity: FileIdentity | None = None
    committed: bool = False


def _same_object(left: FileIdentity, right: FileIdentity) -> bool:
    return (left.device, left.inode, left.links) == (
        right.device,
        right.inode,
        right.links,
    )


def _reject_self_imported_creation(edit: PatchEdit) -> None:
    """A new Python module cannot satisfy a test by copying its own import."""

    if edit.operation != "create" or not edit.path.endswith(".py") or edit.content is None:
        return
    module = edit.path[:-3].replace("/", ".")
    if module.endswith(".__init__"):
        module = module[:-9]
    try:
        tree = ast.parse(edit.content, filename=edit.path)
    except SyntaxError:
        return  # The protected syntax check reports malformed Python.
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(alias.name == module for alias in node.names):
            raise SelfImportPatchError("created Python module imports itself")
        if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module == module:
            raise SelfImportPatchError("created Python module imports itself")


def _ensure_parent(root: Path, target: Path, created: list[Path]) -> None:
    relative = target.parent.relative_to(root)
    current = root
    inspect_directory(current, trusted_root=root)
    for component in relative.parts:
        current /= component
        if current.exists():
            inspect_directory(current, trusted_root=root)
            continue
        made = False
        try:
            current.mkdir()
            made = True
        except FileExistsError:
            pass
        inspect_directory(current, trusted_root=root)
        if made:
            created.append(current)


def _safe_unlink_owned(path: Path, identity: FileIdentity, root: Path) -> bool:
    try:
        current = inspect_regular_file(path, trusted_root=root)
    except Exception:
        return False
    if current == identity:
        try:
            path.unlink()
        except OSError:
            return False
        return True
    return False


def _verified_captured_content(
    path: Path, item: _PreparedEdit, root: Path
) -> FileIdentity | None:
    """Return the live identity only when path contains the captured preimage."""

    if (
        item.original_data is None
        or item.edit.preimage_sha256 is None
    ):
        return None
    try:
        observed = inspect_regular_file(path, trusted_root=root)
        data, opened, digest = read_verified_regular_file(
            path,
            trusted_root=root,
            max_bytes=16 * 1024 * 1024,
            expected_size=len(item.original_data),
            expected_sha256=item.edit.preimage_sha256,
        )
    except Exception:
        return None
    if observed != opened or data != item.original_data or digest != item.edit.preimage_sha256:
        return None
    if item.original_mode is not None and opened.mode & 0o777 != item.original_mode:
        return None
    return observed


def _verified_preimage(
    path: Path, item: _PreparedEdit, root: Path
) -> FileIdentity | None:
    """Return the original identity only when path still contains its preimage."""

    observed = _verified_captured_content(path, item, root)
    if observed is None or observed != item.original_identity:
        return None
    return observed


def _restore_captured_preimage(item: _PreparedEdit, root: Path) -> bool:
    """Recreate a captured preimage without overwriting a concurrent file."""

    if item.original_data is None or item.edit.preimage_sha256 is None:
        return False
    if os.path.lexists(item.target):
        return _verified_preimage(item.target, item, root) is not None
    try:
        with _pin_ancestor_directories(item.target.parent, root):
            with item.target.open("xb") as stream:
                stream.write(item.original_data)
                stream.flush()
                os.fsync(stream.fileno())
        if item.original_mode is not None:
            os.chmod(item.target, item.original_mode)
    except Exception:
        return False
    return _verified_captured_content(item.target, item, root) is not None


class PatchApplier:
    """Apply a bounded set of whole-file edits as one broker transaction."""

    def __init__(self) -> None:
        pass

    def apply(self, arguments: ApplyPatchArguments, session: ToolSession) -> PatchOutcome:
        with session.mutation_lock:
            return self._apply_locked(arguments, session)

    def _apply_locked(
        self, arguments: ApplyPatchArguments, session: ToolSession
    ) -> PatchOutcome:
        root = session.workspace_root
        observed = scan_workspace(root)
        if (
            arguments.expected_source_hash != session.current_source_hash
            or observed.source_hash != session.current_source_hash
        ):
            raise StaleSourceError("patch source hash is stale")

        prepared: list[_PreparedEdit] = []
        created_directories: list[Path] = []
        for edit in sorted(arguments.edits, key=lambda item: item.path.encode("utf-8")):
            if not path_is_within_scope(edit.path, session.write_scope):
                raise PatchApplyError(f"patch path is outside the task write scope: {edit.path}")
            _reject_self_imported_creation(edit)
            target = workspace_path(root, edit.path)
            if edit.operation == "create":
                if os.path.lexists(target):
                    raise ExistingPatchTargetError(f"create target already exists: {edit.path}")
                # Existing ancestors are validated without creating anything yet.
                current = root
                for component in target.parent.relative_to(root).parts:
                    current /= component
                    if not current.exists():
                        break
                    inspect_directory(current, trusted_root=root)
                prepared.append(_PreparedEdit(edit, target, None, None))
                continue

            try:
                original = inspect_regular_file(target, trusted_root=root)
                data, opened, digest = read_verified_regular_file(
                    target,
                    trusted_root=root,
                    max_bytes=16 * 1024 * 1024,
                    expected_sha256=edit.preimage_sha256,
                )
            except Exception as exc:
                raise StaleSourceError(f"patch preimage is unavailable or stale: {edit.path}") from exc
            if not _same_object(original, opened):
                raise StaleSourceError(f"patch preimage changed while read: {edit.path}")
            if digest != edit.preimage_sha256:
                raise StaleSourceError(f"patch preimage hash is stale: {edit.path}")
            prepared.append(
                _PreparedEdit(
                    edit=edit,
                    target=target,
                    original_identity=original,
                    original_mode=target.stat().st_mode & 0o777,
                    original_data=data,
                )
            )

        # All scopes and preimages have been checked. An unchanged batch must
        # not replace files or report successful repair progress.
        if all(
            item.edit.operation == "update"
            and item.edit.content is not None
            and item.original_data == item.edit.content.encode("utf-8")
            for item in prepared
        ):
            raise UnchangedPatchError("patch leaves file contents unchanged")

        try:
            # Create and validate all parent directories before staging files.
            for item in prepared:
                _ensure_parent(root, item.target, created_directories)

            for item in prepared:
                if item.edit.content is None:
                    continue
                temporary = item.target.with_name(
                    f".{item.target.name}.localforge-{uuid4().hex}.tmp"
                )
                encoded = item.edit.content.encode("utf-8")
                with _pin_ancestor_directories(item.target.parent, root):
                    with temporary.open("xb") as stream:
                        stream.write(encoded)
                        stream.flush()
                        os.fsync(stream.fileno())
                        temporary_identity = FileIdentity(
                            device=int(os.fstat(stream.fileno()).st_dev),
                            inode=int(os.fstat(stream.fileno()).st_ino),
                            mode=int(os.fstat(stream.fileno()).st_mode),
                            size=int(os.fstat(stream.fileno()).st_size),
                            modified_ns=int(os.fstat(stream.fileno()).st_mtime_ns),
                            links=int(os.fstat(stream.fileno()).st_nlink),
                            attributes=int(
                                getattr(os.fstat(stream.fileno()), "st_file_attributes", 0)
                            ),
                        )
                if item.original_mode is not None:
                    os.chmod(temporary, item.original_mode)
                    temporary_identity = inspect_regular_file(temporary, trusted_root=root)
                staged, _, staged_hash = read_verified_regular_file(
                    temporary, trusted_root=root, max_bytes=16 * 1024 * 1024
                )
                if staged != encoded or staged_hash != hashlib.sha256(encoded).hexdigest():
                    raise PatchApplyError(f"staged patch content changed: {item.edit.path}")
                item.temporary = temporary
                item.temporary_identity = temporary_identity

            # Recheck every precondition after all staging and before the first commit.
            for item in prepared:
                if item.edit.operation == "create":
                    if os.path.lexists(item.target):
                        raise StaleSourceError(f"create target appeared concurrently: {item.edit.path}")
                    continue
                current = inspect_regular_file(item.target, trusted_root=root)
                if item.original_identity is None or current != item.original_identity:
                    raise StaleSourceError(f"patch preimage changed before commit: {item.edit.path}")
                _, _, digest = read_verified_regular_file(
                    item.target,
                    trusted_root=root,
                    max_bytes=16 * 1024 * 1024,
                    expected_sha256=item.edit.preimage_sha256,
                )
                if digest != item.edit.preimage_sha256:
                    raise StaleSourceError(f"patch preimage hash changed: {item.edit.path}")

            for item in prepared:
                with _pin_ancestor_directories(item.target.parent, root):
                    if item.edit.operation in {"update", "delete"}:
                        backup = item.target.with_name(
                            f".{item.target.name}.localforge-{uuid4().hex}.bak"
                        )
                        # Record the intended path before the move.  If a
                        # filesystem primitive completes and then raises,
                        # rollback can still locate the moved object.
                        item.backup = backup
                        os.replace(item.target, backup)
                        observed_backup = inspect_regular_file(backup, trusted_root=root)
                        if observed_backup != item.original_identity or _verified_preimage(
                            backup, item, root
                        ) is None:
                            raise StaleSourceError(
                                f"patch preimage changed during commit: {item.edit.path}"
                            )
                        item.backup_verified = True
                    if item.edit.operation in {"create", "update"}:
                        assert item.temporary is not None
                        # os.replace preserves the staged file's identity.  Save
                        # it before the move so rollback can identify our file
                        # even if the post-move inspection itself fails.
                        item.replacement_identity = item.temporary_identity
                        os.replace(item.temporary, item.target)
                        item.temporary = None
                        observed_replacement = inspect_regular_file(
                            item.target, trusted_root=root
                        )
                        if (
                            item.replacement_identity is None
                            or not _same_object(
                                observed_replacement, item.replacement_identity
                            )
                        ):
                            raise StaleSourceError(
                                f"patch replacement changed during commit: {item.edit.path}"
                            )
                        item.replacement_identity = observed_replacement
                    item.committed = True

            excluded_backups = {
                item.backup.relative_to(root).as_posix(): item.original_identity
                for item in prepared
                if item.backup is not None and item.original_identity is not None
            }
            result_tree = scan_workspace(root, excluded_files=excluded_backups)
            for item in prepared:
                if item.backup is not None and item.original_identity is not None:
                    verified_backup = _verified_preimage(item.backup, item, root)
                    if verified_backup is None or not _safe_unlink_owned(
                        item.backup, verified_backup, root
                    ):
                        raise StaleSourceError(
                            f"patch backup changed before cleanup: {item.edit.path}"
                        )
                    item.backup = None
                    item.backup_verified = False
            final_tree = scan_workspace(root)
            if final_tree != result_tree:
                raise StaleSourceError("workspace changed during patch finalization")
            session.advance_source_hash(
                expected=arguments.expected_source_hash,
                replacement=final_tree.source_hash,
            )
        except BaseException as exc:
            rollback_error: Exception | None = None
            try:
                self._rollback(prepared, created_directories, root)
            except Exception as cleanup_exc:
                rollback_error = cleanup_exc
            if not isinstance(exc, Exception):
                if rollback_error is not None:
                    exc.add_note(f"patch rollback also failed: {rollback_error}")
                raise
            if rollback_error is not None:
                raise rollback_error from exc
            if isinstance(
                exc,
                (PatchApplyError, StaleSourceError),
            ):
                raise
            raise PatchApplyError("patch filesystem transaction failed") from exc
        else:
            return PatchOutcome(
                source_hash=session.current_source_hash,
                created_paths=tuple(
                    item.edit.path for item in prepared if item.edit.operation == "create"
                ),
                updated_paths=tuple(
                    item.edit.path for item in prepared if item.edit.operation == "update"
                ),
                deleted_paths=tuple(
                    item.edit.path for item in prepared if item.edit.operation == "delete"
                ),
            )
        finally:
            for item in prepared:
                if item.temporary is not None and item.temporary_identity is not None:
                    _safe_unlink_owned(item.temporary, item.temporary_identity, root)

    @staticmethod
    def _rollback(
        prepared: list[_PreparedEdit], created_directories: list[Path], root: Path
    ) -> None:
        rollback_failed = False
        for item in reversed(prepared):
            if (
                not item.committed
                and item.backup is None
                and item.replacement_identity is None
            ):
                continue
            try:
                target_clear = not os.path.lexists(item.target)
                if item.replacement_identity is not None:
                    target_clear = not os.path.lexists(item.target) or _safe_unlink_owned(
                        item.target, item.replacement_identity, root
                    )
                    if not target_clear:
                        rollback_failed = True
                        continue
                elif not target_clear:
                    # A move may have failed before touching the original.  An
                    # exact preimage at the target is already restored; no other
                    # concurrently-created object may be overwritten.
                    if _verified_preimage(item.target, item, root) is None:
                        rollback_failed = True
                        continue

                verified_backup: FileIdentity | None = None
                if item.backup is not None and os.path.lexists(item.backup):
                    verified_backup = _verified_preimage(item.backup, item, root)
                    if verified_backup is None:
                        # Preserve unexpected raced data at the random backup
                        # path instead of restoring or deleting an unowned file.
                        rollback_failed = True

                if item.original_data is not None and not os.path.lexists(item.target):
                    if not _restore_captured_preimage(item, root):
                        rollback_failed = True
                        continue

                if item.original_data is not None and _verified_captured_content(
                    item.target, item, root
                ) is None:
                    rollback_failed = True
                    continue

                if item.backup is not None and verified_backup is not None:
                    if not _safe_unlink_owned(item.backup, verified_backup, root):
                        rollback_failed = True
                    else:
                        item.backup = None
                        item.backup_verified = False
            except Exception:
                rollback_failed = True
        for directory in reversed(created_directories):
            try:
                directory.rmdir()
            except OSError:
                pass
        if rollback_failed:
            raise PatchApplyError("patch failed and its rollback could not be completed")
