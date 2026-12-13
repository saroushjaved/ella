"""Policy-enforcing executor for the seven approved worker tools."""

from __future__ import annotations

import asyncio
import difflib
import hashlib
import inspect
import json
import os
import threading
import time
from pathlib import Path, PurePosixPath
from typing import Protocol
from uuid import UUID

from pydantic import UUID4, JsonValue

from localforge.domain._base import SchemaModel, Sha256
from localforge.errors import (
    ExchangeValidationError,
    ExistingPatchTargetError,
    PatchApplyError,
    PathSecurityError,
    SandboxError,
    SelfImportPatchError,
    StaleSourceError,
    ToolError,
    ToolPolicyError,
    UnchangedPatchError,
)
from localforge.profiles.python import TrustedCheck
from localforge.security.paths import (
    path_is_within_scope,
    read_verified_regular_file,
)
from localforge.tools.contracts import (
    ApplyPatchArguments,
    GitDiffArguments,
    GitStatusArguments,
    ListDirectoryArguments,
    ReadFileArguments,
    RunCheckArguments,
    SearchCodeArguments,
    ToolRequest,
    ToolResult,
    ToolSession,
)
from localforge.tools.patches import PatchApplier
from localforge.tools.registry import ToolRegistry
from localforge.tools.workspace import (
    WorkspaceFile,
    WorkspaceTree,
    require_exact_manifest,
    scan_workspace,
    workspace_path,
)


class CheckDispatchRequest(SchemaModel):
    operation_id: UUID4
    session_id: UUID4
    attempt_id: UUID4
    source_hash: Sha256
    manifest_hash: Sha256
    policy_hash: Sha256
    check: TrustedCheck


class CheckDispatcher(Protocol):
    """M6 supplies an isolated implementation; M4 tests inject a fake."""

    async def dispatch(self, request: CheckDispatchRequest) -> JsonValue: ...


class _AsyncThreadLock:
    """Await a process-local lock without blocking the event-loop thread."""

    def __init__(self, lock: threading.Lock) -> None:
        self.lock = lock

    async def __aenter__(self) -> None:
        acquisition = asyncio.create_task(asyncio.to_thread(self.lock.acquire))
        try:
            await asyncio.shield(acquisition)
        except asyncio.CancelledError:
            if await acquisition:
                self.lock.release()
            raise

    async def __aexit__(self, *_: object) -> None:
        self.lock.release()


class ToolExecutor:
    def __init__(
        self,
        *,
        registry: ToolRegistry | None = None,
        patch_applier: PatchApplier | None = None,
        check_dispatcher: CheckDispatcher | None = None,
        max_result_bytes: int = 256 * 1024,
        max_search_bytes: int = 16 * 1024 * 1024,
        max_diff_file_bytes: int = 1024 * 1024,
        max_diff_total_bytes: int = 8 * 1024 * 1024,
        max_diff_lines: int = 50_000,
    ) -> None:
        if any(
            value < 1
            for value in (
                max_result_bytes,
                max_search_bytes,
                max_diff_file_bytes,
                max_diff_total_bytes,
                max_diff_lines,
            )
        ):
            raise ValueError("tool output, search, and diff limits must be positive")
        self.registry = registry or ToolRegistry()
        self.patch_applier = patch_applier or PatchApplier()
        self.check_dispatcher = check_dispatcher
        self.max_result_bytes = max_result_bytes
        self.max_search_bytes = max_search_bytes
        self.max_diff_file_bytes = max_diff_file_bytes
        self.max_diff_total_bytes = max_diff_total_bytes
        self.max_diff_lines = max_diff_lines

    @staticmethod
    def open_session(
        *,
        operation_id: UUID,
        session_id: UUID,
        attempt_id: UUID,
        source_revision: str,
        workspace_root: Path,
        baseline_manifest,
        write_scope: tuple[str, ...],
        allowed_check_ids: tuple[str, ...],
        check_manifest,
        require_baseline: bool = True,
    ) -> ToolSession:
        root = Path(workspace_root)
        if os.path.normcase(str(root.resolve())) == os.path.normcase(
            str(Path(baseline_manifest.root_path).resolve())
        ):
            raise ValueError("tool workspace must be separate from its immutable baseline")
        tree = scan_workspace(root)
        if require_baseline:
            require_exact_manifest(tree, baseline_manifest)
        return ToolSession(
            operation_id=operation_id,
            session_id=session_id,
            attempt_id=attempt_id,
            source_revision=source_revision,
            current_source_hash=tree.source_hash,
            workspace_root=root.resolve(),
            baseline_manifest=baseline_manifest,
            write_scope=write_scope,
            allowed_check_ids=allowed_check_ids,
            check_manifest=check_manifest,
        )

    async def response_schema(self, session: ToolSession, *, allow_completion: bool):
        async with _AsyncThreadLock(session.operation_lock):
            tree = self._verify_session(session)
            added, modified, deleted = self._status_paths(tree, session)
            changed_paths = tuple(sorted(
                set(added + modified + deleted), key=lambda value: value.encode('utf-8'),
            ))
            directories = {''}
            for item in tree.files:
                directories.update(parent.as_posix() for parent in PurePosixPath(item.path).parents
                                   if parent.as_posix() != '.')
            return self.registry.worker_response_schema(allow_completion=allow_completion,
                source_hash=session.current_source_hash, existing_paths=tuple(item.path for item in tree.files),
                existing_directories=tuple(sorted(directories)),
                allowed_check_ids=session.allowed_check_ids, write_scope=session.write_scope,
                existing_file_hashes={item.path: item.sha256 for item in tree.files},
                changed_paths=changed_paths)

    async def execute(self, request: ToolRequest, session: ToolSession) -> ToolResult:
        started = time.perf_counter_ns()
        try:
            async with _AsyncThreadLock(session.operation_lock):
                self._verify_request_binding(request, session)
                arguments = self.registry.parse(request)
                tree = self._verify_session(session)
                truncated = False
                if isinstance(arguments, ReadFileArguments):
                    value, truncated = self._read_file(arguments, session, tree)
                elif isinstance(arguments, SearchCodeArguments):
                    value, truncated = self._search_code(arguments, session, tree)
                elif isinstance(arguments, ListDirectoryArguments):
                    value, truncated = self._list_directory(arguments, tree)
                elif isinstance(arguments, ApplyPatchArguments):
                    value = self.patch_applier.apply(arguments, session).as_json()
                elif isinstance(arguments, GitDiffArguments):
                    value, truncated = self._git_diff(arguments, session, tree)
                elif isinstance(arguments, GitStatusArguments):
                    value = self._git_status(tree, session)
                elif isinstance(arguments, RunCheckArguments):
                    value = await self._run_check(arguments, request, session)
                else:  # pragma: no cover - registry union is exhaustive
                    raise ToolPolicyError("unregistered tool argument type")
                value, value_truncated = self._bound_json(value)
            return ToolResult(
                call_id=request.call_id,
                ok=True,
                value=value,
                truncated=truncated or value_truncated,
                duration_ms=self._duration_ms(started),
            )
        except Exception as exc:
            return ToolResult(
                call_id=request.call_id,
                ok=False,
                error_class=self._error_class(exc),
                stderr=self._safe_error_message(exc),
                duration_ms=self._duration_ms(started),
            )

    @staticmethod
    def _verify_request_binding(request: ToolRequest, session: ToolSession) -> None:
        if request.operation_id != session.operation_id:
            raise ToolPolicyError("tool request belongs to another operation")
        if request.attempt_id != session.attempt_id:
            raise ToolPolicyError("tool request belongs to another attempt")
        if request.session_id != session.session_id:
            raise ToolPolicyError("tool request belongs to another session")
        if request.source_hash != session.current_source_hash:
            raise StaleSourceError("tool request source hash is stale")

    @staticmethod
    def _duration_ms(started: int) -> int:
        return max(0, (time.perf_counter_ns() - started) // 1_000_000)

    @staticmethod
    def _error_class(exc: Exception) -> str:
        if isinstance(exc, (StaleSourceError, ExchangeValidationError)):
            return "stale_source"
        if isinstance(exc, PatchApplyError):
            return "patch_rejected"
        if isinstance(exc, PathSecurityError):
            return "path_policy"
        if isinstance(exc, ToolPolicyError):
            return "policy_rejected"
        if isinstance(exc, UnicodeError):
            return "unsupported_text"
        if isinstance(exc, FileNotFoundError):
            return "not_found"
        if isinstance(exc, SandboxError):
            return "sandbox_unavailable"
        if isinstance(exc, (ValueError, TypeError)):
            return "invalid_request"
        if isinstance(exc, ToolError):
            return "tool_error"
        return "internal_error"

    @staticmethod
    def _safe_error_message(exc: Exception) -> str:
        # Never reflect absolute host paths or raw exception representations.
        if isinstance(exc, ExistingPatchTargetError):
            return ('Create requires an absent path. For an existing file, use read_file, '
                    'then update with its sha256 as preimage_sha256.')
        if isinstance(exc, UnchangedPatchError):
            return ('The patch leaves file contents unchanged. Inspect the current '
                    'file and submit a changed replacement that addresses the failing check. '
                    'This is not a stale-hash error; changing hashes or reasoning alone '
                    'does not change file contents.')
        if isinstance(exc, SelfImportPatchError):
            return ('A new Python module cannot import itself. Define the symbols '
                    'used by the acceptance test; do not copy the test into the module.')
        messages = {
            "stale_source": "The workspace source hash or file preimage is stale.",
            "patch_rejected": "The patch was rejected by workspace policy.",
            "path_policy": "A requested path violates workspace policy.",
            "policy_rejected": "The tool request violates broker policy.",
            "unsupported_text": "The requested content is not supported UTF-8 text.",
            "not_found": "The requested workspace path does not exist.",
            "sandbox_unavailable": "The isolated check could not run in Windows Sandbox.",
            "invalid_request": "The tool arguments do not match the registered schema.",
            "tool_error": "The tool could not complete safely.",
            "internal_error": "The tool failed without exposing host details.",
        }
        return messages[ToolExecutor._error_class(exc)]

    def _verify_session(self, session: ToolSession) -> WorkspaceTree:
        baseline = session.baseline_manifest
        if baseline.attempt_id != session.attempt_id:
            raise ToolPolicyError("tool session attempt does not match its source manifest")
        if baseline.source_revision != session.source_revision:
            raise ToolPolicyError("tool session revision does not match its source manifest")
        if os.path.normcase(str(session.workspace_root.resolve())) == os.path.normcase(
            str(Path(baseline.root_path).resolve())
        ):
            raise ToolPolicyError("mutable tool workspace aliases the immutable baseline")
        tree = scan_workspace(session.workspace_root)
        if tree.source_hash != session.current_source_hash:
            raise StaleSourceError("workspace content changed outside the broker")
        return tree

    def _read_file(
        self,
        arguments: ReadFileArguments,
        session: ToolSession,
        tree: WorkspaceTree,
    ) -> tuple[dict[str, JsonValue], bool]:
        entry = tree.by_path().get(arguments.path)
        if entry is None:
            raise FileNotFoundError(arguments.path)
        if (
            arguments.expected_sha256 is not None
            and arguments.expected_sha256 != entry.sha256
        ):
            raise StaleSourceError("read_file expected hash is stale")
        path = workspace_path(session.workspace_root, arguments.path)
        content, _, digest = read_verified_regular_file(
            path,
            trusted_root=session.workspace_root,
            # Verify the full pinned file before returning a bounded excerpt.
            # max_bytes bounds model-visible text, not the hash verification.
            max_bytes=min(1024 * 1024, entry.byte_length),
            expected_size=entry.byte_length,
            expected_sha256=entry.sha256,
        )
        text = content.decode("utf-8", errors="strict")
        lines = text.splitlines(keepends=True)
        start = arguments.start_line - 1
        end = arguments.end_line if arguments.end_line is not None else len(lines)
        selection = "".join(lines[start:end]).encode('utf-8')
        if arguments.byte_offset > len(selection):
            raise ValueError('read offset exceeds selected text')
        # Strict decoding rejects offsets inside a UTF-8 character. The returned
        # cursor advances only over complete characters, including on long lines.
        remaining = selection[arguments.byte_offset:].decode('utf-8', errors='strict')
        selected, truncated = self._bound_text(remaining, arguments.max_bytes)
        cursor = arguments.byte_offset + len(selected.encode('utf-8'))
        return (
            {
                "path": arguments.path,
                "sha256": digest,
                "content": selected,
                "start_line": arguments.start_line,
                "end_line": min(end, len(lines)),
                "total_lines": len(lines),
                "byte_offset": arguments.byte_offset,
                "next_byte_offset": cursor if truncated else None,
                "selected_byte_length": len(selection),
            },
            truncated,
        )

    def _search_code(
        self,
        arguments: SearchCodeArguments,
        session: ToolSession,
        tree: WorkspaceTree,
    ) -> tuple[dict[str, JsonValue], bool]:
        query = arguments.query if arguments.case_sensitive else arguments.query.casefold()
        known_files = {entry.path for entry in tree.files}
        known_directories = {
            parent.as_posix()
            for entry in tree.files
            for parent in PurePosixPath(entry.path).parents
            if str(parent) != "."
        }
        if arguments.path and arguments.path not in known_files | known_directories:
            raise FileNotFoundError(arguments.path)
        searched = 0
        matches: list[dict[str, JsonValue]] = []
        truncated = False
        for entry in tree.files:
            if arguments.path and not path_is_within_scope(entry.path, (arguments.path,)):
                continue
            searched += entry.byte_length
            if searched > self.max_search_bytes:
                truncated = True
                break
            raw, _, _ = read_verified_regular_file(
                workspace_path(session.workspace_root, entry.path),
                trusted_root=session.workspace_root,
                max_bytes=entry.byte_length,
                expected_size=entry.byte_length,
                expected_sha256=entry.sha256,
            )
            try:
                text = raw.decode("utf-8", errors="strict")
            except UnicodeDecodeError:
                continue
            for line_number, line in enumerate(text.splitlines(), start=1):
                haystack = line if arguments.case_sensitive else line.casefold()
                offset = haystack.find(query)
                if offset < 0:
                    continue
                preview, preview_truncated = self._bound_text(line, 1024)
                truncated = truncated or preview_truncated
                matches.append(
                    {
                        "path": entry.path,
                        "line": line_number,
                        "column": offset + 1,
                        "preview": preview,
                    }
                )
                if len(matches) >= arguments.max_results:
                    truncated = True
                    return {"query": arguments.query, "matches": matches}, truncated
        return {"query": arguments.query, "matches": matches}, truncated

    @staticmethod
    def _list_directory(
        arguments: ListDirectoryArguments, tree: WorkspaceTree
    ) -> tuple[dict[str, JsonValue], bool]:
        prefix = arguments.path.rstrip("/")
        directories = {
            parent.as_posix()
            for item in tree.files
            for parent in PurePosixPath(item.path).parents
            if str(parent) != "."
        }
        if prefix and prefix not in directories:
            raise FileNotFoundError(prefix)
        entries: dict[str, dict[str, JsonValue]] = {}
        for item in tree.files:
            if prefix:
                if not path_is_within_scope(item.path, (prefix,)) or item.path == prefix:
                    continue
                remainder = item.path[len(prefix) + 1 :]
            else:
                remainder = item.path
            parts = remainder.split("/")
            if not arguments.recursive and len(parts) > 1:
                path = f"{prefix}/{parts[0]}" if prefix else parts[0]
                entries[path] = {"path": path, "kind": "directory"}
                continue
            path = item.path
            entries[path] = {
                "path": path,
                "kind": "file",
                "sha256": item.sha256,
                "byte_length": item.byte_length,
            }
            if arguments.recursive:
                parent = PurePosixPath(path).parent
                while str(parent) not in {"", ".", prefix}:
                    value = parent.as_posix()
                    entries.setdefault(value, {"path": value, "kind": "directory"})
                    parent = parent.parent
        ordered = [entries[key] for key in sorted(entries, key=lambda value: value.encode("utf-8"))]
        truncated = len(ordered) > arguments.max_entries
        return {"path": arguments.path, "entries": ordered[: arguments.max_entries]}, truncated

    @staticmethod
    def _status_paths(
        tree: WorkspaceTree, session: ToolSession
    ) -> tuple[list[str], list[str], list[str]]:
        baseline = {entry.path: entry for entry in session.baseline_manifest.entries}
        current = tree.by_path()
        added = sorted(set(current) - set(baseline), key=lambda value: value.encode("utf-8"))
        deleted = sorted(set(baseline) - set(current), key=lambda value: value.encode("utf-8"))
        modified = sorted(
            (
                path
                for path in set(current) & set(baseline)
                if (
                    current[path].sha256,
                    current[path].mode,
                    current[path].byte_length,
                )
                != (
                    baseline[path].sha256,
                    baseline[path].mode,
                    baseline[path].byte_length,
                )
            ),
            key=lambda value: value.encode("utf-8"),
        )
        return added, modified, deleted

    def _git_status(self, tree: WorkspaceTree, session: ToolSession) -> dict[str, JsonValue]:
        added, modified, deleted = self._status_paths(tree, session)
        return {
            "clean": not (added or modified or deleted),
            "added": added,
            "modified": modified,
            "deleted": deleted,
            "source_hash": tree.source_hash,
        }

    def _git_diff(
        self,
        arguments: GitDiffArguments,
        session: ToolSession,
        tree: WorkspaceTree,
    ) -> tuple[dict[str, JsonValue], bool]:
        added, modified, deleted = self._status_paths(tree, session)
        paths = sorted(
            set(added + modified + deleted), key=lambda value: value.encode("utf-8")
        )
        if arguments.paths:
            paths = [
                path
                for path in paths
                if any(path_is_within_scope(path, (scope,)) for scope in arguments.paths)
            ]
        baseline = {entry.path: entry for entry in session.baseline_manifest.entries}
        current = tree.by_path()
        chunks: list[str] = []
        rendered_bytes = 0
        consumed_input = 0
        output_limit = min(arguments.max_bytes, max(self.max_result_bytes - 1024, 1))
        truncated = False

        def append(value: str) -> bool:
            nonlocal rendered_bytes, truncated
            encoded = value.encode("utf-8")
            remaining = output_limit - rendered_bytes
            if len(encoded) <= remaining:
                chunks.append(value)
                rendered_bytes += len(encoded)
                return True
            if remaining > 0:
                chunks.append(encoded[:remaining].decode("utf-8", errors="ignore"))
                rendered_bytes = output_limit
            truncated = True
            return False

        for path in sorted(paths, key=lambda value: value.encode("utf-8")):
            old_entry = baseline.get(path)
            new_entry = current.get(path)
            input_bytes = (old_entry.byte_length if old_entry else 0) + (
                new_entry.byte_length if new_entry else 0
            )
            if (
                (old_entry and old_entry.byte_length > self.max_diff_file_bytes)
                or (new_entry and new_entry.byte_length > self.max_diff_file_bytes)
                or consumed_input + input_bytes > self.max_diff_total_bytes
            ):
                truncated = True
                if not append(
                    f"Files a/{path} and b/{path} differ "
                    "(content omitted by diff input limit)\n"
                ):
                    break
                continue
            consumed_input += input_bytes
            old = self._read_snapshot_text(path, old_entry, session)
            new = self._read_workspace_text(path, new_entry, session)
            if old is None or new is None:
                if not append(f"Binary files a/{path} and b/{path} differ\n"):
                    break
                continue
            old_lines = old.splitlines(keepends=True)
            new_lines = new.splitlines(keepends=True)
            if len(old_lines) + len(new_lines) > self.max_diff_lines:
                truncated = True
                if not append(
                    f"Files a/{path} and b/{path} differ "
                    "(content omitted by diff line limit)\n"
                ):
                    break
                continue
            for fragment in difflib.unified_diff(
                old_lines,
                new_lines,
                fromfile=f"a/{path}",
                tofile=f"b/{path}",
                lineterm="\n",
            ):
                if not append(fragment):
                    break
            if rendered_bytes >= output_limit:
                break
        return {"diff": "".join(chunks), "paths": paths}, truncated

    @staticmethod
    def _read_snapshot_text(path: str, entry, session: ToolSession) -> str | None:
        if entry is None:
            return ""
        data, _, _ = read_verified_regular_file(
            workspace_path(Path(session.baseline_manifest.root_path), path),
            trusted_root=Path(session.baseline_manifest.root_path),
            max_bytes=entry.byte_length,
            expected_size=entry.byte_length,
            expected_sha256=entry.sha256,
        )
        try:
            return data.decode("utf-8", errors="strict")
        except UnicodeDecodeError:
            return None

    @staticmethod
    def _read_workspace_text(
        path: str, entry: WorkspaceFile | None, session: ToolSession
    ) -> str | None:
        if entry is None:
            return ""
        data, _, _ = read_verified_regular_file(
            workspace_path(session.workspace_root, path),
            trusted_root=session.workspace_root,
            max_bytes=entry.byte_length,
            expected_size=entry.byte_length,
            expected_sha256=entry.sha256,
        )
        try:
            return data.decode("utf-8", errors="strict")
        except UnicodeDecodeError:
            return None

    async def _run_check(
        self,
        arguments: RunCheckArguments,
        request: ToolRequest,
        session: ToolSession,
    ) -> JsonValue:
        check = session.resolve_check(arguments.command_id)
        if self.check_dispatcher is None:
            raise ToolPolicyError("no isolated check dispatcher is configured")
        dispatch = CheckDispatchRequest(
            operation_id=request.operation_id,
            session_id=session.session_id,
            attempt_id=session.attempt_id,
            source_hash=session.current_source_hash,
            manifest_hash=session.check_manifest.manifest_hash,
            policy_hash=session.check_manifest.policy_hash,
            check=check,
        )
        result = self.check_dispatcher.dispatch(dispatch)
        if not inspect.isawaitable(result):
            raise ToolPolicyError("check dispatcher must be asynchronous")
        return await result

    def _bound_text(self, value: str, limit: int | None = None) -> tuple[str, bool]:
        maximum = min(limit or self.max_result_bytes, self.max_result_bytes)
        encoded = value.encode("utf-8")
        if len(encoded) <= maximum:
            return value, False
        return encoded[:maximum].decode("utf-8", errors="ignore"), True

    def _bound_json(self, value: JsonValue) -> tuple[JsonValue, bool]:
        encoded = json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
        if len(encoded) <= self.max_result_bytes:
            return value, False
        # Structured output cannot be byte-sliced safely.  Return a stable
        # bounded summary; large content belongs in the later artifact store.
        return {
            "omitted": True,
            "byte_length": len(encoded),
            "sha256": hashlib.sha256(encoded).hexdigest(),
        }, True
