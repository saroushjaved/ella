from __future__ import annotations

import os
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest


GitRunner = Callable[[Path, str], subprocess.CompletedProcess[str]]


@pytest.fixture
def run_git() -> GitRunner:
    """Run Git without inheriting user or system configuration."""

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
            "GIT_AUTHOR_NAME": "LocalForge Test",
            "GIT_AUTHOR_EMAIL": "localforge-test@localhost",
            "GIT_COMMITTER_NAME": "LocalForge Test",
            "GIT_COMMITTER_EMAIL": "localforge-test@localhost",
            "GIT_AUTHOR_DATE": "2026-09-18T00:00:00 +0000",
            "GIT_COMMITTER_DATE": "2026-09-18T00:00:00 +0000",
        }
    )

    def invoke(cwd: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(
            ["git", "--no-pager", *arguments],
            cwd=cwd,
            env=environment,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        assert result.returncode == 0, (
            f"git {' '.join(arguments)} failed with {result.returncode}: {result.stderr}"
        )
        return result

    return invoke


@pytest.fixture
def clean_repository(tmp_path: Path, run_git: GitRunner) -> Path:
    repository = tmp_path / "repository"
    repository.mkdir()
    run_git(repository, "init", "--quiet", "--initial-branch=main")
    (repository / "tracked.txt").write_text("original\n", encoding="utf-8")
    run_git(repository, "add", "--", "tracked.txt")
    run_git(repository, "commit", "--quiet", "-m", "initial")
    return repository
