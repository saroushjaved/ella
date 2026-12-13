"""Recover only the retained interrupted Linux diagnostic, without inference."""
import asyncio
import argparse
import json
from pathlib import Path
from uuid import UUID

from localforge.benchmarks.catalog import load_project
from localforge.config import Settings
from localforge.conductor.control import ControlService
from localforge.conductor.owner_lock import StateRootOwner
from localforge.conductor.runtime import LocalRuntimeFactory
from localforge.persistence.sqlite import SQLiteStore
from localforge.persistence.store import StateStore


async def main(args):
    assets = Path(__file__).resolve().parents[1]
    state = args.state.resolve()
    shared = LocalRuntimeFactory(assets, execution_backend='linux_docker')
    with StateRootOwner(state) as owner:
        database = SQLiteStore(owner.state_root)
        try:
            control = ControlService(store=StateStore(database), owner=owner,
                runtime_factory=shared, settings=Settings.from_toml(assets / 'docs/linux-executor.toml'),
                profile=load_project('expense_cli').check_profile())
            project = control.store.get_project(args.project)
            runtime = shared(project, control)
            first = await runtime.recover(project)
            await runtime.recover(control.store.get_project(project.id))
            print(json.dumps({'status': 'recovered', 'inference_started': shared.server is not None,
                'result': first.model_dump(mode='json') if first else None}))
        finally:
            database.close()
    await shared.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--state', type=Path, required=True)
    parser.add_argument('--project', type=UUID, required=True)
    asyncio.run(main(parser.parse_args()))
