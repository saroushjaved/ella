from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from localforge.repository.manager import RepositoryManager


NOW = datetime(2026, 9, 20, tzinfo=timezone.utc)
INTEGRATION_REF = "refs/localforge/integration"


class InjectedCrash(RuntimeError):
    pass


def _manager(repository: Path, state_root: Path) -> RepositoryManager:
    manager = RepositoryManager(repository, state_root, clock=lambda: NOW)
    manager.admit(create_repo=False, integration_ref=INTEGRATION_REF)
    return manager


def test_retry_quarantines_marker_owned_partial_worktree_and_recreates_it(
    tmp_path: Path,
    clean_repository: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state_root = tmp_path / "state"
    manager = _manager(clean_repository, state_root)
    admission = manager.require_admitted()
    identifiers = {
        "operation_id": uuid4(),
        "project_id": uuid4(),
        "task_id": uuid4(),
        "attempt_id": uuid4(),
    }
    original_run = manager.git.run
    crashed = False

    def crash_during_add(arguments, **kwargs):
        nonlocal crashed
        if not crashed and arguments[:2] == ["worktree", "add"]:
            Path(arguments[-2]).mkdir(parents=True)
            crashed = True
            raise InjectedCrash("worktree add interrupted")
        return original_run(arguments, **kwargs)

    monkeypatch.setattr(manager.git, "run", crash_during_add)
    with pytest.raises(InjectedCrash, match="interrupted"):
        manager.create_attempt_workspace(
            **identifiers,
            base_sha=admission.initial_sha,
        )

    workspace = manager.create_attempt_workspace(
        **identifiers,
        base_sha=admission.initial_sha,
    )

    assert (
        Path(workspace.path) / "tracked.txt"
    ).read_text(encoding="utf-8") == "original\n"
    quarantine = (
        state_root
        / "worktree-quarantine"
        / identifiers["project_id"].hex
        / identifiers["task_id"].hex
        / (
            f"{identifiers['attempt_id'].hex}."
            f"{identifiers['operation_id'].hex}.incomplete"
        )
    )
    assert quarantine.is_dir()


def test_idempotent_workspace_reopen_preserves_completed_worker_edits(
    tmp_path: Path,
    clean_repository: Path,
) -> None:
    manager = _manager(clean_repository, tmp_path / "state")
    admission = manager.require_admitted()
    identifiers = {
        "operation_id": uuid4(),
        "project_id": uuid4(),
        "task_id": uuid4(),
        "attempt_id": uuid4(),
    }
    first = manager.create_attempt_workspace(
        **identifiers,
        base_sha=admission.initial_sha,
    )
    root = Path(first.path)
    (root / "tracked.txt").write_bytes(b"worker edit\n")
    (root / "added.txt").write_bytes(b"worker addition\n")

    second = manager.create_attempt_workspace(
        **identifiers,
        base_sha=admission.initial_sha,
    )

    assert second == first
    assert (root / "tracked.txt").read_bytes() == b"worker edit\n"
    assert (root / "added.txt").read_bytes() == b"worker addition\n"
