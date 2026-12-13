"""Rebuild retained context read-only; do not execute generated project code."""
import argparse
import asyncio
import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

from localforge.conductor.feedback import previous_attempt_items
from localforge.conductor.runtime import LocalRuntimeFactory, ProjectRuntime
from localforge.conductor.service import Conductor
from localforge.conductor.token_limits import bound_local_request
from localforge.agents.prompts import reviewer_messages
from localforge.models import CancellationToken
from localforge.models.protocol import ModelRequest, ModelRole, review_action_schema
from localforge.persistence.store import StateStore
from localforge.repository.exchange import SnapshotEntry, SnapshotManifest, build_snapshot_manifest
from localforge.tools.workspace import scan_workspace


async def main(args):
    assets = Path(__file__).resolve().parents[1]
    args.root.mkdir(exist_ok=False)
    db = sqlite3.connect((args.state.resolve() / 'localforge.sqlite3').as_uri() + '?mode=ro', uri=True)
    db.row_factory = sqlite3.Row

    class ReadOnlyDB:
        @contextmanager
        def read_transaction(self):
            yield db

        def fetch_one(self, sql, parameters=()):
            return db.execute(sql, parameters).fetchone()

        def fetch_all(self, sql, parameters=()):
            return db.execute(sql, parameters).fetchall()

    store = StateStore(ReadOnlyDB())
    attempt = store.get_attempt(args.attempt)
    task = store.get_task(attempt.task_id)
    project = args.state.resolve() / 'projects' / task.project_id.hex
    source = project / 'worker-inputs' / attempt.id.hex
    tree = scan_workspace(source, allow_worktree_git_pointer=False)
    manifest = build_snapshot_manifest(operation_id=uuid4(), project_id=task.project_id,
        task_id=task.id, attempt_id=attempt.id, source_revision=attempt.base_sha,
        root_path=source, entries=tuple(SnapshotEntry(path=f.path, sha256=f.sha256,
            byte_length=f.byte_length, mode=f.mode) for f in tree.files), created_at=datetime.now(UTC))
    if args.original_snapshot:
        path = next(project.glob(f'exchanges/**/{attempt.id.hex}/*/snapshot.json'))
        manifest = SnapshotManifest.model_validate_json(path.read_bytes())
    attempt = attempt.model_copy(update={'input_manifest_hash': manifest.manifest_hash})
    previous = previous_attempt_items(project, store, task, attempt)
    shared = LocalRuntimeFactory(assets, execution_backend='linux_docker')
    try:
        await shared.ready(args.root)
        runtime = SimpleNamespace(shared=shared, conductor=SimpleNamespace(_cancel=CancellationToken()))
        async def counter(payload):
            return await ProjectRuntime._context_tokens(runtime, payload, for_review=args.review)
        context = await Conductor._repair_context(SimpleNamespace(context_input_limit=2816,
            context_token_counter=counter, review_token_counter=counter),
            SimpleNamespace(source=manifest), task, attempt, previous, for_review=args.review)
        (args.root / 'context.json').write_text(json.dumps(context.model_dump(mode='json'), indent=2))
        print('Context rebuilt:', context.estimated_tokens)
        if args.review:
            audit = next(project.glob('model-audits/worker-*.json'))
            old = json.loads(audit.read_bytes())['document']['exchanges'][0]['request']
            request = ModelRequest.model_validate_json(json.dumps(old))
            schema = review_action_schema()
            schema['properties']['findings']['minItems'] = 1
            schema['required'] = [*schema.get('required', ()), 'findings']
            request = request.model_copy(update={'role': ModelRole.REVIEWER, 'prompt_version': 'reviewer-v1',
                'messages': reviewer_messages(context, worker_summary='Diagnose the retained failed implementation.',
                    verification=None), 'source_hash': tree.source_hash, 'context_hash': context.bundle_hash,
                'response_schema': schema})
            bounded = await bound_local_request(request, 2816, shared.count_input_tokens, CancellationToken())
            response = await shared.server.provider().complete(bounded.request, cancel=CancellationToken())
            (args.root / 'review.json').write_text(json.dumps({'request': bounded.request.model_dump(mode='json'),
                'response': response.model_dump(mode='json')}, indent=2))
            print(response.content)
    finally:
        db.close()
        await shared.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--state', type=Path, required=True)
    parser.add_argument('--attempt', type=UUID, required=True)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--original-snapshot', action='store_true')
    parser.add_argument('--review', action='store_true')
    asyncio.run(main(parser.parse_args()))
