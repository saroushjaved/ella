"""Recover an interrupted benchmark using existing M10 fences, without inference."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from uuid import UUID

from localforge.conductor.owner_lock import StateRootOwner
from localforge.conductor.recovery import RecoveryService
from localforge.persistence.sqlite import SQLiteStore
from localforge.persistence.store import StateStore
from localforge.repository.manager import RepositoryManager


async def recover(root, project_id):
    from uuid import uuid4

    with StateRootOwner(root) as owner:
        database = SQLiteStore(owner.state_root)
        try:
            store = StateStore(database)
            project = store.get_project(project_id)
            if project is None:
                raise ValueError('project_missing')
            project_root = owner.state_root / 'projects' / project.id.hex
            manager = RepositoryManager(Path(project.repository_path), project_root)
            recovery = RecoveryService(store=store, manager=manager, state_root=project_root,
                session_id=uuid4(), owner=owner)
            result = await recovery.recover(project.id)
            repeated = await recovery.recover(project.id)
            if repeated.interrupted_attempt_ids or repeated.stopped_sandbox_ids:
                raise ValueError('recovery_not_idempotent')
            print(json.dumps({'recovered': result.model_dump(mode='json'),
                'idempotent_repeat': True, 'inference_started': False}, indent=2))
            return 0
        finally:
            database.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state-root', type=Path, required=True)
    parser.add_argument('--project', type=UUID, required=True)
    args = parser.parse_args()
    root = args.state_root.resolve()
    allowed = Path(__file__).resolve().parents[1] / 'build'
    if not root.is_relative_to(allowed):
        parser.error('diagnostic state must be under workspace/build')
    return asyncio.run(recover(root, args.project))


if __name__ == '__main__':
    raise SystemExit(main())
