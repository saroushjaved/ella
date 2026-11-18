"""Create one temporary READY project without inference for the Qt boundary test."""
from __future__ import annotations

import argparse
import asyncio
import os
import subprocess
from pathlib import Path
from uuid import uuid4

from localforge.conductor.control import ControlService
from localforge.conductor.ipc import ControlRequest
from localforge.conductor.owner_lock import StateRootOwner
from localforge.models.protocol import PlanAction, PlanTaskDraft
from localforge.persistence.sqlite import SQLiteStore
from localforge.persistence.store import StateStore


def git(repository: Path, *arguments: str) -> None:
    environment = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    environment.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0", "GIT_AUTHOR_NAME": "ELLA Boundary Test",
        "GIT_AUTHOR_EMAIL": "ella-boundary@localhost", "GIT_COMMITTER_NAME": "ELLA Boundary Test",
        "GIT_COMMITTER_EMAIL": "ella-boundary@localhost"})
    subprocess.run(["git", *arguments], cwd=repository, check=True, capture_output=True,
                   timeout=30, env=environment)


async def seed(state_root: Path, repository: Path) -> str:
    repository.mkdir(parents=True)
    git(repository, "init", "--quiet", "--initial-branch=main")
    (repository / "seed.py").write_text("print('seed')\n", encoding="utf-8")
    git(repository, "add", "--", "seed.py")
    git(repository, "commit", "--quiet", "-m", "seed")
    owner = StateRootOwner(state_root).acquire()
    database = SQLiteStore(owner.state_root)
    try:
        service = ControlService(store=StateStore(database), owner=owner)
        project_id = uuid4()
        initialized = await service.handle(ControlRequest(operation_id=project_id, command="init",
            arguments={"repository": str(repository.resolve()), "objective": "Model-free boundary fixture"}))
        if initialized.status != "completed":
            raise RuntimeError(initialized.error_type or "init_failed")
        plan = PlanAction(summary="One inert test task", tasks=(PlanTaskDraft(key="seed",
            title="Seed task", description="Retained but never executed", write_scope=("seed.py",),
            required_check_ids=("pytest",)),))
        frozen = await service.handle(ControlRequest(operation_id=uuid4(), command="plan",
            project_id=project_id, expected_version=initialized.project_version,
            arguments={"plan": plan.model_dump(mode="json")}))
        if frozen.status != "completed":
            raise RuntimeError(frozen.error_type or "plan_failed")
        await service.close()
        return str(project_id)
    finally:
        database.close()
        owner.release()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--state-root", type=Path, required=True)
    parser.add_argument("--repository", type=Path, required=True)
    args = parser.parse_args()
    print(asyncio.run(seed(args.state_root.resolve(), args.repository.resolve())), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
