from __future__ import annotations

import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from localforge.errors import GitCommandError, RepositoryAdmissionError
from localforge.repository._git import GitProcess, runtime_name
from localforge.repository.manager import RepositoryManager



NOW = datetime(2026, 9, 18, tzinfo=timezone.utc)
INTEGRATION_REF = "refs/localforge/integration"


def manager_for(repository: Path, state_root: Path) -> RepositoryManager:
    return RepositoryManager(repository, state_root, clock=lambda: NOW)


def _make_executable_script(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\nset -eu\n" + body, encoding="utf-8", newline="\n")
    path.chmod(0o755)


def test_preplanted_predictable_scratch_hooks_are_never_executed(
    tmp_path: Path,
    clean_repository: Path,
    run_git,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state_root = tmp_path / "state"
    scratch = state_root / "git-runtime" / runtime_name(clean_repository)
    scratch.parent.mkdir(parents=True)
    run_git(tmp_path, "init", "--quiet", "--bare", str(scratch))

    sentinel = tmp_path / "scratch-hook-executed"
    monkeypatch.setenv("LOCALFORGE_HOOK_SENTINEL", str(sentinel))
    hook = scratch / "hooks" / "reference-transaction"
    _make_executable_script(
        hook,
        'printf executed > "$LOCALFORGE_HOOK_SENTINEL"\n',
    )
    run_git(scratch, "config", "core.hooksPath", str(hook.parent))

    with pytest.raises(RepositoryAdmissionError, match="unmarked Git runtime"):
        manager_for(clean_repository, state_root).admit(
            create_repo=False,
            integration_ref=INTEGRATION_REF,
        )
    assert not sentinel.exists()


@pytest.mark.parametrize("tamper", ["template", "hooks"])
def test_tampered_per_process_git_runtime_is_rejected_before_git_runs(
    tmp_path: Path,
    clean_repository: Path,
    tamper: str,
) -> None:
    manager = manager_for(clean_repository, tmp_path / "state")
    if tamper == "template":
        (manager.git.template_dir / "config").write_text(
            "[core]\n\thooksPath = attacker\n", encoding="utf-8"
        )
        expected = "template directory is not empty"
    else:
        manager.git.hooks_dir.mkdir()
        expected = "disabled hooks path unexpectedly exists"

    with pytest.raises(GitCommandError, match=expected):
        manager.admit(create_repo=False, integration_ref=INTEGRATION_REF)


def test_git_executable_is_not_resolved_from_current_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_git_text = shutil.which("git")
    if real_git_text is None:
        pytest.skip("Git is unavailable")
    real_git = Path(real_git_text).resolve()
    rogue_directory = tmp_path / "attacker-current-directory"
    rogue_directory.mkdir()
    rogue_name = "git.exe" if os.name == "nt" else "git"
    rogue = rogue_directory / rogue_name
    rogue.write_bytes(b"not the trusted Git executable\n")
    rogue.chmod(0o755)

    monkeypatch.chdir(rogue_directory)
    monkeypatch.setenv("PATH", os.pathsep.join((str(rogue_directory), str(real_git.parent))))

    process = GitProcess(rogue_directory / "state")

    assert Path(process.executable).samefile(real_git)
    assert not Path(process.executable).samefile(rogue)


@pytest.mark.skipif(os.name != "nt", reason="exercises Windows batch resolution")
@pytest.mark.parametrize("suffix", [".bat", ".cmd"])
@pytest.mark.parametrize("resolution", ["explicit", "path"])
def test_windows_batch_git_is_rejected_without_execution(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    suffix: str,
    resolution: str,
) -> None:
    rogue_directory = tmp_path / "attacker-path"
    rogue_directory.mkdir()
    rogue = rogue_directory / f"git{suffix}"
    sentinel = tmp_path / "batch-git-executed"
    rogue.write_text(
        '@echo off\r\n@echo executed>"%LOCALFORGE_GIT_SENTINEL%"\r\n',
        encoding="utf-8",
        newline="",
    )
    monkeypatch.setenv("LOCALFORGE_GIT_SENTINEL", str(sentinel))

    if resolution == "explicit":
        executable = str(rogue)
    else:
        monkeypatch.setenv("PATH", str(rogue_directory))
        executable = "git"

    with pytest.raises(RepositoryAdmissionError, match="Git executable was not found"):
        GitProcess(tmp_path / "state", executable=executable)

    assert not sentinel.exists()


def test_lock_suffix_is_rejected_as_an_integration_ref(
    tmp_path: Path,
    clean_repository: Path,
) -> None:
    with pytest.raises(RepositoryAdmissionError):
        manager_for(clean_repository, tmp_path / "state").admit(
            create_repo=False,
            integration_ref="refs/localforge/integration.lock",
        )


def test_symbolic_integration_ref_is_rejected(
    tmp_path: Path,
    clean_repository: Path,
    run_git,
) -> None:
    run_git(
        clean_repository,
        "symbolic-ref",
        INTEGRATION_REF,
        "refs/heads/main",
    )

    with pytest.raises(RepositoryAdmissionError):
        manager_for(clean_repository, tmp_path / "state").admit(
            create_repo=False,
            integration_ref=INTEGRATION_REF,
        )


def test_checked_out_unborn_integration_ref_is_rejected_before_ref_creation(
    tmp_path: Path,
    clean_repository: Path,
    run_git,
) -> None:
    linked = tmp_path / "linked"
    run_git(
        clean_repository,
        "worktree",
        "add",
        "--detach",
        str(linked),
        "HEAD",
    )
    run_git(linked, "symbolic-ref", "HEAD", INTEGRATION_REF)
    manager = manager_for(clean_repository, tmp_path / "state")

    with pytest.raises(RepositoryAdmissionError, match="unchecked out"):
        manager.admit(create_repo=False, integration_ref=INTEGRATION_REF)

    observed = manager.git.run(
        ["-C", str(clean_repository), "rev-parse", "--verify", INTEGRATION_REF],
        check=False,
    )
    assert observed.returncode != 0


def test_resumed_admission_accepts_persisted_initial_and_advanced_tip(
    tmp_path: Path,
    clean_repository: Path,
    run_git,
) -> None:
    state_root = tmp_path / "state"
    initial = manager_for(clean_repository, state_root).admit(
        create_repo=False,
        integration_ref=INTEGRATION_REF,
    )
    tree = run_git(clean_repository, "rev-parse", "HEAD^{tree}").stdout.strip()
    advanced_tip = run_git(
        clean_repository,
        "commit-tree",
        tree,
        "-p",
        initial.initial_sha,
        "-m",
        "integrated candidate",
    ).stdout.strip()
    run_git(
        clean_repository,
        "update-ref",
        INTEGRATION_REF,
        advanced_tip,
        initial.initial_sha,
    )

    resumed = manager_for(clean_repository, state_root).admit(
        create_repo=False,
        integration_ref=INTEGRATION_REF,
        expected_initial_sha=initial.initial_sha,
        expected_integration_tip=advanced_tip,
    )

    assert resumed.initial_sha == initial.initial_sha
    assert resumed.integration_tip == advanced_tip


def test_immediate_post_commit_admission_is_deterministic_and_does_not_mutate_user_index(
    tmp_path: Path,
    clean_repository: Path,
    run_git,
) -> None:
    (clean_repository / "tracked.txt").write_text("fresh commit\n", encoding="utf-8")
    run_git(clean_repository, "add", "--", "tracked.txt")
    run_git(clean_repository, "commit", "--quiet", "-m", "fresh commit")
    index_path = Path(
        run_git(
            clean_repository,
            "rev-parse",
            "--path-format=absolute",
            "--git-path",
            "index",
        ).stdout.strip()
    )
    index_before = index_path.read_bytes()
    state_root = tmp_path / "state"

    first = manager_for(clean_repository, state_root).admit(
        create_repo=False,
        integration_ref=INTEGRATION_REF,
    )
    second = manager_for(clean_repository, state_root).admit(
        create_repo=False,
        integration_ref=INTEGRATION_REF,
        expected_initial_sha=first.initial_sha,
        expected_integration_tip=first.integration_tip,
    )

    assert first == second
    assert index_path.read_bytes() == index_before


def test_repository_filter_and_hook_configuration_cannot_run_side_effects(
    tmp_path: Path,
    clean_repository: Path,
    run_git,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attributes = clean_repository / ".gitattributes"
    attributes.write_text("tracked.txt filter=localforge-pwn\n", encoding="utf-8")
    run_git(clean_repository, "add", "--", ".gitattributes")
    run_git(clean_repository, "commit", "--quiet", "-m", "track attributes")

    filter_sentinel = tmp_path / "filter-executed"
    hook_sentinel = tmp_path / "hook-executed"
    filter_script = tmp_path / "attacker" / "filter.sh"
    hook = tmp_path / "attacker" / "hooks" / "reference-transaction"
    _make_executable_script(
        filter_script,
        'printf executed > "$LOCALFORGE_FILTER_SENTINEL"\ncat\n',
    )
    _make_executable_script(
        hook,
        'printf executed > "$LOCALFORGE_HOOK_SENTINEL"\n',
    )
    monkeypatch.setenv("LOCALFORGE_FILTER_SENTINEL", str(filter_sentinel))
    monkeypatch.setenv("LOCALFORGE_HOOK_SENTINEL", str(hook_sentinel))
    run_git(
        clean_repository,
        "config",
        "filter.localforge-pwn.clean",
        f'"{filter_script.as_posix()}"',
    )
    run_git(clean_repository, "config", "core.hooksPath", str(hook.parent))

    admission = manager_for(clean_repository, tmp_path / "state").admit(
        create_repo=False,
        integration_ref=INTEGRATION_REF,
    )

    assert admission.integration_tip == admission.initial_sha
    assert not filter_sentinel.exists()
    assert not hook_sentinel.exists()


def test_sha256_repository_is_admitted_when_git_supports_it(
    tmp_path: Path,
    run_git,
) -> None:
    git_executable = shutil.which("git")
    if git_executable is None:
        pytest.skip("Git is unavailable")
    probe = tmp_path / "sha256-probe.git"
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith("GIT_")
    }
    environment.update(
        {
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
            "GCM_INTERACTIVE": "Never",
        }
    )
    supported = subprocess.run(
        [git_executable, "init", "--quiet", "--bare", "--object-format=sha256", str(probe)],
        cwd=tmp_path,
        env=environment,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=30,
        check=False,
    )
    if supported.returncode != 0:
        pytest.skip("installed Git does not support SHA-256 repositories")

    repository = tmp_path / "sha256-repository"
    run_git(
        tmp_path,
        "init",
        "--quiet",
        "--initial-branch=main",
        "--object-format=sha256",
        str(repository),
    )
    (repository / "tracked.txt").write_text("sha256\n", encoding="utf-8")
    run_git(repository, "add", "--", "tracked.txt")
    run_git(repository, "commit", "--quiet", "-m", "initial sha256")

    admission = manager_for(repository, tmp_path / "state").admit(
        create_repo=False,
        integration_ref=INTEGRATION_REF,
    )

    assert admission.object_format == "sha256"
    assert len(admission.initial_sha) == 64
    assert admission.integration_tip == admission.initial_sha
