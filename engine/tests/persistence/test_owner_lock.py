from __future__ import annotations

import errno
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from localforge.conductor.owner_lock import StateRootOwner
from localforge.errors import OwnerAlreadyRunningError, PersistenceError


def test_two_owners_in_one_process_cannot_start(tmp_path: Path) -> None:
    root = tmp_path / "owner"
    with StateRootOwner(root) as first:
        assert first.held
        with pytest.raises(OwnerAlreadyRunningError, match="already owned"):
            StateRootOwner(root).acquire()
    with StateRootOwner(root) as replacement:
        assert replacement.held


def test_owner_lock_is_exclusive_across_processes(tmp_path: Path) -> None:
    root = tmp_path / "owner-process"
    code = (
        "from pathlib import Path; "
        "from localforge.conductor.owner_lock import StateRootOwner; "
        "from localforge.errors import OwnerAlreadyRunningError; "
        f"root=Path({str(root)!r}); "
        "owner=StateRootOwner(root); "
        "\ntry:\n owner.acquire()\nexcept OwnerAlreadyRunningError:\n raise SystemExit(17)\n"
        "else:\n owner.release()\n"
    )
    with StateRootOwner(root):
        result = subprocess.run(
            [sys.executable, "-c", code],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        assert result.returncode == 17, result.stderr
    result = subprocess.run(
        [sys.executable, "-c", code],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_owner_records_diagnostics_and_pipe_placeholder(tmp_path: Path) -> None:
    owner = StateRootOwner(tmp_path / "diagnostics")
    with owner:
        document = json.loads(owner.diagnostic_path.read_text(encoding="utf-8"))
        assert document["pid"] > 0
        assert document["owner_token"] == str(owner.owner_token)
        assert document["pipe_endpoint"].startswith(r"\\.\pipe\localforge-")
        assert document["pipe_security_scope"] == "current_user"
        assert document["pipe_requires_explicit_acl"] is True
    released = json.loads(owner.diagnostic_path.read_text(encoding="utf-8"))
    assert released["acquired_at"].endswith("Z")
    assert released["released_at"].endswith("Z")


def test_failed_diagnostic_write_releases_lock_and_resets_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "diagnostic-failure"
    owner = StateRootOwner(root)

    def fail_write(*, released_at: str | None) -> None:
        raise OSError("injected diagnostic failure")

    monkeypatch.setattr(owner, "_write_diagnostic", fail_write)
    with pytest.raises(PersistenceError, match="could not establish"):
        owner.acquire()
    assert not owner.held
    owner.release()
    with StateRootOwner(root) as replacement:
        assert replacement.held


def test_non_contention_lock_error_is_reported_as_persistence_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = StateRootOwner(tmp_path / "lock-io-failure")

    def fail_lock() -> None:
        raise OSError(errno.EIO, "injected lock I/O failure")

    monkeypatch.setattr(owner, "_lock_nonblocking", fail_lock)
    with pytest.raises(PersistenceError, match="could not establish"):
        owner.acquire()
    assert not owner.held
    with StateRootOwner(owner.state_root) as replacement:
        assert replacement.held


def test_canonical_path_aliases_share_one_lock(tmp_path: Path) -> None:
    root = tmp_path / "alias"
    with StateRootOwner(root):
        with pytest.raises(OwnerAlreadyRunningError):
            StateRootOwner(root / ".").acquire()


def test_abrupt_holder_exit_releases_os_lock(tmp_path: Path) -> None:
    root = tmp_path / "abrupt"
    code = (
        "import time; from pathlib import Path; "
        "from localforge.conductor.owner_lock import StateRootOwner; "
        f"owner=StateRootOwner(Path({str(root)!r})).acquire(); "
        "print('READY', flush=True); time.sleep(60)"
    )
    process = subprocess.Popen(
        [sys.executable, "-c", code], stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        assert process.stdout is not None
        assert process.stdout.readline().strip() == "READY"
        process.kill()
        process.wait(timeout=10)
        deadline = time.monotonic() + 5
        while True:
            try:
                with StateRootOwner(root) as replacement:
                    assert replacement.held
                break
            except OwnerAlreadyRunningError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.05)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=10)
