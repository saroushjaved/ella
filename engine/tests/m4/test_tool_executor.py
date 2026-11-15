from __future__ import annotations

import asyncio
import hashlib
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

import pytest

from localforge.errors import SandboxUnavailableError
from localforge.profiles.python import build_python_profile
from localforge.repository.exchange import SnapshotEntry, build_snapshot_manifest
from localforge.tools import ToolRequest
from localforge.tools import executor as executor_module
from localforge.tools import patches as patch_module
from localforge.tools.contracts import ApplyPatchArguments, PatchEdit
from localforge.tools.executor import CheckDispatchRequest, ToolExecutor

NOW = datetime(2026, 9, 20, tzinfo=timezone.utc)


def test_sandbox_outage_has_safe_tool_error() -> None:
    error = SandboxUnavailableError('host path and CLI details must remain private')
    assert ToolExecutor._error_class(error) == 'sandbox_unavailable'
    assert ToolExecutor._safe_error_message(error) == (
        'The isolated check could not run in Windows Sandbox.'
    )
OPERATION_ID = UUID("10000000-0000-4000-8000-000000000001")
SESSION_ID = UUID("20000000-0000-4000-8000-000000000002")
PROJECT_ID = UUID("30000000-0000-4000-8000-000000000003")
TASK_ID = UUID("40000000-0000-4000-8000-000000000004")
ATTEMPT_ID = UUID("50000000-0000-4000-8000-000000000005")
REVISION = "a" * 40


class RecordingDispatcher:
    def __init__(self) -> None:
        self.requests: list[CheckDispatchRequest] = []

    async def dispatch(self, request: CheckDispatchRequest):
        self.requests.append(request)
        return {"accepted": True, "command_id": request.check.command_id}


def _write(root: Path, relative: str, content: bytes) -> None:
    target = root.joinpath(*relative.split("/"))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)


def _setup(tmp_path: Path, dispatcher=None):
    source = tmp_path / "source"
    workspace = tmp_path / "workspace"
    source.mkdir()
    files = {
        "src/app.py": b"def value():\n    return 1\n",
        "src/old.py": b"OLD = True\n",
        "tests/test_app.py": b"from src.app import value\n",
        "notes.bin": b"\xff\x00",
    }
    for relative, content in files.items():
        _write(source, relative, content)
    shutil.copytree(source, workspace)
    entries = tuple(
        SnapshotEntry(
            path=relative,
            sha256=hashlib.sha256(content).hexdigest(),
            byte_length=len(content),
        )
        for relative, content in sorted(files.items())
    )
    manifest = build_snapshot_manifest(
        operation_id=OPERATION_ID,
        project_id=PROJECT_ID,
        task_id=TASK_ID,
        attempt_id=ATTEMPT_ID,
        source_revision=REVISION,
        root_path=source.resolve(),
        entries=entries,
        created_at=NOW,
    )
    executor = ToolExecutor(check_dispatcher=dispatcher)
    session = executor.open_session(
        operation_id=OPERATION_ID,
        session_id=SESSION_ID,
        attempt_id=ATTEMPT_ID,
        source_revision=REVISION,
        workspace_root=workspace.resolve(),
        baseline_manifest=manifest,
        write_scope=("src",),
        allowed_check_ids=("pytest",),
        check_manifest=build_python_profile(),
    )
    return source, workspace, executor, session


def _request(session, name: str, arguments: dict, **overrides) -> ToolRequest:
    values = {
        "call_id": UUID("60000000-0000-4000-8000-000000000006"),
        "operation_id": session.operation_id,
        "session_id": session.session_id,
        "attempt_id": session.attempt_id,
        "source_hash": session.current_source_hash,
        "name": name,
        "arguments": arguments,
    }
    values.update(overrides)
    return ToolRequest(**values)


def _execute(executor: ToolExecutor, session, name: str, arguments: dict):
    return asyncio.run(
        executor.execute(
            _request(session, name, arguments),
            session,
        )
    )


def test_read_search_and_list_are_bounded_literal_and_source_fenced(tmp_path: Path) -> None:
    _, workspace, executor, session = _setup(tmp_path)
    digest = hashlib.sha256((workspace / "src" / "app.py").read_bytes()).hexdigest()

    read = _execute(
        executor,
        session,
        "read_file",
        {"path": "src/app.py", "expected_sha256": digest, "start_line": 1, "end_line": 1},
    )
    assert read.ok and read.value["content"] == "def value():\n"

    sentinel = workspace / "owned.txt"
    search = _execute(
        executor,
        session,
        "search_code",
        {"query": "-e value; echo owned > owned.txt", "path": "src"},
    )
    assert search.ok and search.value["matches"] == []
    assert not sentinel.exists()

    listing = _execute(executor, session, "list_directory", {"path": "src"})
    assert listing.ok
    assert [item["path"] for item in listing.value["entries"]] == [
        "src/app.py",
        "src/old.py",
    ]

    (workspace / "src" / "app.py").write_bytes(b"external mutation\n")
    stale = _execute(executor, session, "read_file", {"path": "src/app.py"})
    assert not stale.ok and stale.error_class == "stale_source"
    assert str(tmp_path) not in (stale.stderr or "")


def test_binary_read_and_missing_directory_fail_without_host_path(tmp_path: Path) -> None:
    _, _, executor, session = _setup(tmp_path)
    binary = _execute(executor, session, "read_file", {"path": "notes.bin"})
    missing = _execute(executor, session, "list_directory", {"path": "missing"})
    assert not binary.ok and binary.error_class == "unsupported_text"
    assert not missing.ok and missing.error_class == "not_found"
    assert str(tmp_path) not in (binary.stderr or "")


def test_patch_updates_status_and_diff_without_invoking_git(tmp_path: Path) -> None:
    _, workspace, executor, session = _setup(tmp_path)
    old_app = (workspace / "src" / "app.py").read_bytes()
    old_old = (workspace / "src" / "old.py").read_bytes()
    result = _execute(
        executor,
        session,
        "apply_patch",
        {
            "expected_source_hash": session.current_source_hash,
            "edits": [
                {
                    "operation": "update",
                    "path": "src/app.py",
                    "preimage_sha256": hashlib.sha256(old_app).hexdigest(),
                    "content": "def value():\n    return 2\n",
                },
                {
                    "operation": "create",
                    "path": "src/new.py",
                    "content": "NEW = True\n",
                },
                {
                    "operation": "delete",
                    "path": "src/old.py",
                    "preimage_sha256": hashlib.sha256(old_old).hexdigest(),
                },
            ],
        },
    )
    assert result.ok
    assert result.value["source_hash"] == session.current_source_hash
    assert (workspace / "src" / "app.py").read_bytes().endswith(b"return 2\n")
    assert not (workspace / "src" / "old.py").exists()

    status = _execute(executor, session, "git_status", {})
    assert status.ok
    assert status.value == {
        "clean": False,
        "added": ["src/new.py"],
        "modified": ["src/app.py"],
        "deleted": ["src/old.py"],
        "source_hash": session.current_source_hash,
    }
    diff = _execute(executor, session, "git_diff", {"paths": ["src"]})
    assert diff.ok
    assert "-    return 1" in diff.value["diff"]
    assert "+    return 2" in diff.value["diff"]
    assert "src/new.py" in diff.value["paths"]
    assert "src/old.py" in diff.value["paths"]


def test_patch_prevalidates_all_edits_and_enforces_scope(tmp_path: Path) -> None:
    _, workspace, executor, session = _setup(tmp_path)
    before = {
        path.relative_to(workspace).as_posix(): path.read_bytes()
        for path in workspace.rglob("*")
        if path.is_file()
    }
    app_hash = hashlib.sha256(before["src/app.py"]).hexdigest()
    invalid = _execute(
        executor,
        session,
        "apply_patch",
        {
            "expected_source_hash": session.current_source_hash,
            "edits": [
                {
                    "operation": "update",
                    "path": "src/app.py",
                    "preimage_sha256": app_hash,
                    "content": "changed\n",
                },
                {
                    "operation": "update",
                    "path": "src/old.py",
                    "preimage_sha256": "0" * 64,
                    "content": "bad\n",
                },
            ],
        },
    )
    assert not invalid.ok and invalid.error_class == "stale_source"
    after = {
        path.relative_to(workspace).as_posix(): path.read_bytes()
        for path in workspace.rglob("*")
        if path.is_file()
    }
    assert after == before

    outside = _execute(
        executor,
        session,
        "apply_patch",
        {
            "expected_source_hash": session.current_source_hash,
            "edits": [{"operation": "create", "path": "tests/owned.py", "content": "x=1\n"}],
        },
    )
    assert not outside.ok and outside.error_class == "patch_rejected"
    assert not (workspace / "tests" / "owned.py").exists()


def test_run_check_maps_only_task_allowed_trusted_ids(tmp_path: Path) -> None:
    dispatcher = RecordingDispatcher()
    _, _, executor, session = _setup(tmp_path, dispatcher)
    accepted = _execute(executor, session, "run_check", {"command_id": "pytest"})
    assert accepted.ok and accepted.value == {"accepted": True, "command_id": "pytest"}
    assert len(dispatcher.requests) == 1
    request = dispatcher.requests[0]
    assert request.check.argv == ("-m", "pytest", "-q")
    assert request.source_hash == session.current_source_hash

    override = _execute(
        executor,
        session,
        "run_check",
        {"command_id": "pytest", "shell": "pytest && echo owned"},
    )
    unknown = _execute(executor, session, "run_check", {"command_id": "ruff"})
    assert not override.ok and override.error_class == "invalid_request"
    assert not unknown.ok and unknown.error_class == "invalid_request"
    assert len(dispatcher.requests) == 1


def test_patch_rejects_hardlinked_workspace_before_mutation(tmp_path: Path) -> None:
    _, workspace, executor, session = _setup(tmp_path)
    os.link(workspace / "src" / "app.py", workspace / "src" / "alias.py")
    result = _execute(
        executor,
        session,
        "apply_patch",
        {
            "expected_source_hash": session.current_source_hash,
            "edits": [{"operation": "create", "path": "src/new.py", "content": "x=1\n"}],
        },
    )
    assert not result.ok and result.error_class == "path_policy"
    assert not (workspace / "src" / "new.py").exists()


@pytest.mark.parametrize(
    ("field", "replacement", "error_class"),
    (
        ("operation_id", UUID("10000000-0000-4000-8000-000000000009"), "policy_rejected"),
        ("session_id", UUID("20000000-0000-4000-8000-000000000009"), "policy_rejected"),
        ("attempt_id", UUID("50000000-0000-4000-8000-000000000009"), "policy_rejected"),
        ("source_hash", "f" * 64, "stale_source"),
    ),
)
def test_tool_request_is_bound_to_operation_session_attempt_and_source(
    tmp_path: Path, field: str, replacement, error_class: str
) -> None:
    _, _, executor, session = _setup(tmp_path)
    request = _request(
        session,
        "read_file",
        {"path": "src/app.py"},
        **{field: replacement},
    )

    result = asyncio.run(executor.execute(request, session))

    assert not result.ok
    assert result.error_class == error_class


def test_queued_request_is_rejected_after_patch_advances_source(tmp_path: Path) -> None:
    _, workspace, executor, session = _setup(tmp_path)
    stale_read = _request(session, "read_file", {"path": "src/app.py"})
    original = (workspace / "src" / "app.py").read_bytes()

    patched = _execute(
        executor,
        session,
        "apply_patch",
        {
            "expected_source_hash": session.current_source_hash,
            "edits": [
                {
                    "operation": "update",
                    "path": "src/app.py",
                    "preimage_sha256": hashlib.sha256(original).hexdigest(),
                    "content": "def value():\n    return 2\n",
                }
            ],
        },
    )
    result = asyncio.run(executor.execute(stale_read, session))

    assert patched.ok
    assert not result.ok and result.error_class == "stale_source"


def test_read_file_rejects_mutation_between_tree_scan_and_handle_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, workspace, executor, session = _setup(tmp_path)
    target = workspace / "src" / "app.py"
    original_read = executor_module.read_verified_regular_file
    raced = False

    def mutate_then_read(path: Path, **kwargs):
        nonlocal raced
        if Path(path) == target and not raced:
            raced = True
            target.write_bytes(b"def value():\n    return 9\n")
        return original_read(path, **kwargs)

    monkeypatch.setattr(executor_module, "read_verified_regular_file", mutate_then_read)
    result = _execute(executor, session, "read_file", {"path": "src/app.py"})

    assert raced
    assert not result.ok and result.error_class == "stale_source"
    assert result.value is None


def test_patch_rolls_back_every_edit_when_second_commit_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, workspace, executor, session = _setup(tmp_path)
    app = workspace / "src" / "app.py"
    old = workspace / "src" / "old.py"
    app_before = app.read_bytes()
    old_before = old.read_bytes()
    real_replace = patch_module.os.replace
    injected = False

    def fail_after_second_backup_move(source, destination):
        nonlocal injected
        source_path = Path(source)
        destination_path = Path(destination)
        if (
            not injected
            and source_path == old
            and destination_path.name.endswith(".bak")
        ):
            injected = True
            real_replace(source, destination)
            raise OSError("injected mid-commit failure")
        return real_replace(source, destination)

    monkeypatch.setattr(patch_module.os, "replace", fail_after_second_backup_move)
    result = _execute(
        executor,
        session,
        "apply_patch",
        {
            "expected_source_hash": session.current_source_hash,
            "edits": [
                {
                    "operation": "update",
                    "path": "src/app.py",
                    "preimage_sha256": hashlib.sha256(app_before).hexdigest(),
                    "content": "def value():\n    return 2\n",
                },
                {
                    "operation": "update",
                    "path": "src/old.py",
                    "preimage_sha256": hashlib.sha256(old_before).hexdigest(),
                    "content": "OLD = False\n",
                },
            ],
        },
    )

    assert injected
    assert not result.ok and result.error_class == "patch_rejected"
    assert app.read_bytes() == app_before
    assert old.read_bytes() == old_before
    assert not tuple((workspace / "src").glob(".*.localforge-*"))


def test_patch_preserves_unexpected_backup_and_restores_captured_preimage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, workspace, executor, session = _setup(tmp_path)
    target = workspace / "src" / "app.py"
    before = target.read_bytes()
    racer_data = b"def value():\n    return 8\n"
    racer_stash = tmp_path / "racer-stash.py"
    real_replace = patch_module.os.replace
    injected = False

    def swap_before_backup(source, destination):
        nonlocal injected
        source_path = Path(source)
        destination_path = Path(destination)
        if (
            not injected
            and source_path == target
            and destination_path.name.endswith(".bak")
        ):
            injected = True
            real_replace(source_path, racer_stash)
            source_path.write_bytes(racer_data)
            return real_replace(source_path, destination_path)
        return real_replace(source, destination)

    monkeypatch.setattr(patch_module.os, "replace", swap_before_backup)
    result = _execute(
        executor,
        session,
        "apply_patch",
        {
            "expected_source_hash": session.current_source_hash,
            "edits": [
                {
                    "operation": "update",
                    "path": "src/app.py",
                    "preimage_sha256": hashlib.sha256(before).hexdigest(),
                    "content": "def value():\n    return 2\n",
                }
            ],
        },
    )

    backups = tuple((workspace / "src").glob(".app.py.localforge-*.bak"))
    assert injected
    assert not result.ok and result.error_class == "patch_rejected"
    assert target.read_bytes() == before
    assert racer_stash.read_bytes() == before
    assert len(backups) == 1 and backups[0].read_bytes() == racer_data


def test_patch_revalidates_backup_content_before_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, workspace, executor, session = _setup(tmp_path)
    target = workspace / "src" / "app.py"
    before = target.read_bytes()
    racer_data = b"def value():\n    return 8\n"
    real_scan = patch_module.scan_workspace
    injected = False

    def mutate_after_result_scan(root, **kwargs):
        nonlocal injected
        tree = real_scan(root, **kwargs)
        exclusions = kwargs.get("excluded_files") or {}
        if exclusions and not injected:
            injected = True
            backup_path = workspace.joinpath(*next(iter(exclusions)).split("/"))
            backup_path.write_bytes(racer_data)
        return tree

    monkeypatch.setattr(patch_module, "scan_workspace", mutate_after_result_scan)
    result = _execute(
        executor,
        session,
        "apply_patch",
        {
            "expected_source_hash": session.current_source_hash,
            "edits": [
                {
                    "operation": "update",
                    "path": "src/app.py",
                    "preimage_sha256": hashlib.sha256(before).hexdigest(),
                    "content": "def value():\n    return 2\n",
                }
            ],
        },
    )

    backups = tuple((workspace / "src").glob(".app.py.localforge-*.bak"))
    assert injected
    assert not result.ok and result.error_class == "patch_rejected"
    assert target.read_bytes() == before
    assert len(backups) == 1 and backups[0].read_bytes() == racer_data


def test_patch_rolls_back_after_baseexception_during_committed_replace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, workspace, executor, session = _setup(tmp_path)
    target = workspace / "src" / "app.py"
    before = target.read_bytes()
    real_replace = patch_module.os.replace
    injected = False

    def interrupt_after_replacement(source, destination):
        nonlocal injected
        source_path = Path(source)
        destination_path = Path(destination)
        if (
            not injected
            and source_path.name.endswith(".tmp")
            and destination_path == target
        ):
            injected = True
            real_replace(source, destination)
            raise KeyboardInterrupt("injected interruption")
        return real_replace(source, destination)

    monkeypatch.setattr(patch_module.os, "replace", interrupt_after_replacement)
    arguments = ApplyPatchArguments(
        expected_source_hash=session.current_source_hash,
        edits=(
            PatchEdit(
                operation="update",
                path="src/app.py",
                preimage_sha256=hashlib.sha256(before).hexdigest(),
                content="def value():\n    return 2\n",
            ),
        ),
    )

    with pytest.raises(KeyboardInterrupt, match="injected interruption"):
        executor.patch_applier.apply(arguments, session)

    assert injected
    assert target.read_bytes() == before
    assert not tuple((workspace / "src").glob(".*.localforge-*"))


def test_concurrent_tool_calls_are_serialized_through_check_dispatch(
    tmp_path: Path,
) -> None:
    _, workspace, executor, session = _setup(tmp_path)
    original = (workspace / "src" / "app.py").read_bytes()

    async def scenario():
        started = asyncio.Event()
        release = asyncio.Event()

        class BlockingDispatcher:
            async def dispatch(self, request: CheckDispatchRequest):
                started.set()
                await release.wait()
                return {"accepted": True, "command_id": request.check.command_id}

        executor.check_dispatcher = BlockingDispatcher()
        check = _request(session, "run_check", {"command_id": "pytest"})
        patch = _request(
            session,
            "apply_patch",
            {
                "expected_source_hash": session.current_source_hash,
                "edits": [
                    {
                        "operation": "update",
                        "path": "src/app.py",
                        "preimage_sha256": hashlib.sha256(original).hexdigest(),
                        "content": "def value():\n    return 2\n",
                    }
                ],
            },
        )
        check_task = asyncio.create_task(executor.execute(check, session))
        await asyncio.wait_for(started.wait(), timeout=2)
        patch_task = asyncio.create_task(executor.execute(patch, session))
        await asyncio.sleep(0.05)
        assert not patch_task.done()
        assert (workspace / "src" / "app.py").read_bytes() == original
        release.set()
        return await check_task, await patch_task

    check_result, patch_result = asyncio.run(scenario())

    assert check_result.ok
    assert patch_result.ok
    assert (workspace / "src" / "app.py").read_text(encoding="utf-8").endswith(
        "return 2\n"
    )
