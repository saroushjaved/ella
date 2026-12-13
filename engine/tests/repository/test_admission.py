from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from localforge.errors import RepositoryAdmissionError
from localforge.repository.manager import RepositoryManager

NOW = datetime(2026, 9, 18, tzinfo=timezone.utc)
INTEGRATION_REF = "refs/localforge/integration"


def manager_for(repository: Path, state_root: Path) -> RepositoryManager:
    return RepositoryManager(repository, state_root, clock=lambda: NOW)


def test_clean_repository_is_admitted_and_initializes_private_ref(
    tmp_path: Path, clean_repository: Path, run_git
) -> None:
    expected_head = run_git(clean_repository, "rev-parse", "HEAD").stdout.strip()

    admission = manager_for(clean_repository, tmp_path / "state").admit(
        create_repo=False,
        integration_ref=INTEGRATION_REF,
    )

    assert Path(admission.repository_path) == clean_repository.resolve()
    assert admission.initial_sha == expected_head
    assert admission.integration_tip == expected_head
    assert admission.integration_ref == INTEGRATION_REF
    assert admission.object_format in {"sha1", "sha256"}
    assert (
        run_git(clean_repository, "rev-parse", "--verify", INTEGRATION_REF)
        .stdout.strip()
        == expected_head
    )


def test_clean_repository_admission_is_idempotent(
    tmp_path: Path, clean_repository: Path
) -> None:
    manager = manager_for(clean_repository, tmp_path / "state")
    first = manager.admit(create_repo=False, integration_ref=INTEGRATION_REF)
    second = manager.admit(create_repo=False, integration_ref=INTEGRATION_REF)
    assert second == first


def test_unstaged_tracked_change_is_rejected(
    tmp_path: Path, clean_repository: Path
) -> None:
    (clean_repository / "tracked.txt").write_text("changed\n", encoding="utf-8")

    with pytest.raises(RepositoryAdmissionError, match="staged or unstaged"):
        manager_for(clean_repository, tmp_path / "state").admit(
            create_repo=False,
            integration_ref=INTEGRATION_REF,
        )


def test_staged_change_is_rejected(
    tmp_path: Path, clean_repository: Path, run_git
) -> None:
    (clean_repository / "tracked.txt").write_text("staged\n", encoding="utf-8")
    run_git(clean_repository, "add", "--", "tracked.txt")

    with pytest.raises(RepositoryAdmissionError, match="staged or unstaged"):
        manager_for(clean_repository, tmp_path / "state").admit(
            create_repo=False,
            integration_ref=INTEGRATION_REF,
        )


def test_untracked_file_is_rejected(tmp_path: Path, clean_repository: Path) -> None:
    (clean_repository / "untracked.txt").write_text("untracked\n", encoding="utf-8")

    with pytest.raises(RepositoryAdmissionError, match="untracked"):
        manager_for(clean_repository, tmp_path / "state").admit(
            create_repo=False,
            integration_ref=INTEGRATION_REF,
        )


def test_nonrepository_directory_is_rejected(tmp_path: Path) -> None:
    repository = tmp_path / "not-a-repository"
    repository.mkdir()
    (repository / "existing.txt").write_text("do not overwrite\n", encoding="utf-8")

    with pytest.raises(RepositoryAdmissionError):
        manager_for(repository, tmp_path / "state").admit(
            create_repo=False,
            integration_ref=INTEGRATION_REF,
        )
    assert (repository / "existing.txt").read_text(encoding="utf-8") == "do not overwrite\n"
    assert not (repository / ".git").exists()


def test_create_repo_never_initializes_nonempty_directory(tmp_path: Path) -> None:
    repository = tmp_path / "nonempty"
    repository.mkdir()
    sentinel = repository / "sentinel.txt"
    sentinel.write_text("preserve me\n", encoding="utf-8")

    with pytest.raises(RepositoryAdmissionError, match="nonempty"):
        manager_for(repository, tmp_path / "state").admit(
            create_repo=True,
            integration_ref=INTEGRATION_REF,
        )
    assert sentinel.read_text(encoding="utf-8") == "preserve me\n"
    assert not (repository / ".git").exists()


def test_bare_repository_is_rejected(
    tmp_path: Path, run_git
) -> None:
    repository = tmp_path / "bare.git"
    repository.mkdir()
    run_git(repository, "init", "--quiet", "--bare")

    with pytest.raises(RepositoryAdmissionError):
        manager_for(repository, tmp_path / "state").admit(
            create_repo=False,
            integration_ref=INTEGRATION_REF,
        )


def test_empty_directory_requires_explicit_creation_authorization(tmp_path: Path) -> None:
    repository = tmp_path / "empty"
    repository.mkdir()

    with pytest.raises(RepositoryAdmissionError, match="explicit create_repo"):
        manager_for(repository, tmp_path / "state").admit(
            create_repo=False,
            integration_ref=INTEGRATION_REF,
        )
    assert tuple(repository.iterdir()) == ()


def test_explicit_empty_directory_creation_makes_initial_commit_and_ref(
    tmp_path: Path, run_git
) -> None:
    repository = tmp_path / "created"
    repository.mkdir()

    admission = manager_for(repository, tmp_path / "state").admit(
        create_repo=True,
        integration_ref=INTEGRATION_REF,
    )

    head = run_git(repository, "rev-parse", "--verify", "HEAD^{commit}").stdout.strip()
    integration_tip = run_git(
        repository, "rev-parse", "--verify", INTEGRATION_REF
    ).stdout.strip()
    assert admission.initial_sha == head
    assert admission.integration_tip == head == integration_tip
    assert run_git(repository, "status", "--porcelain").stdout == ""


def test_integration_ref_must_be_private_to_localforge(
    tmp_path: Path, clean_repository: Path
) -> None:
    with pytest.raises(RepositoryAdmissionError, match="private"):
        manager_for(clean_repository, tmp_path / "state").admit(
            create_repo=False,
            integration_ref="refs/heads/main",
        )
