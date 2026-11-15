"""Read-only replay using verified scoped source and actual prior failure records."""
import asyncio
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4
from contextlib import contextmanager

from localforge.agents.prompts import reviewer_messages
from localforge.config import Settings
from localforge.conductor.feedback import compact_repair_items, previous_attempt_items
from localforge.conductor.runtime import LocalRuntimeFactory, ProjectRuntime
from types import SimpleNamespace
from localforge.conductor.token_limits import bound_local_request
from localforge.context import ContextBudget, ContextProvider
from localforge.models import CancellationToken
from localforge.models.protocol import ModelRequest, review_action_schema
from localforge.persistence.store import StateStore
from localforge.repository.exchange import SnapshotEntry, build_snapshot_manifest
from localforge.tools.workspace import scan_workspace
from localforge.security import path_is_within_scope


async def main():
    assets = Path(__file__).resolve().parents[1]
    root = assets / 'build/m33-native-review-replay1'
    root.mkdir(exist_ok=False)
    state = assets / 'build/m32review1/expense_cli/w1-s1-r1-a0/r001/state'
    audit = next(state.glob('projects/*/model-audits/reviewer-0eb8e78c38c34f18b9cb7a049e091f2a.json'))
    old = json.loads(audit.read_bytes())['document']['exchanges'][0]
    request = ModelRequest.model_validate_json(json.dumps(old['request']))
    db = sqlite3.connect((state / 'localforge.sqlite3').as_uri() + '?mode=ro', uri=True)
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
    attempt = store.get_attempt(request.attempt_id)
    task = store.get_task(attempt.task_id)
    project_root = audit.parent.parent
    feedback = previous_attempt_items(project_root, store, task, attempt)
    source = project_root / 'worker-inputs' / attempt.id.hex
    tree = scan_workspace(source, allow_worktree_git_pointer=False)
    if tree.source_hash != request.source_hash:
        raise ValueError('retained source changed since review')
    entries = tuple(SnapshotEntry(path=f.path, sha256=f.sha256, byte_length=f.byte_length,
        mode=f.mode) for f in tree.files)
    manifest = build_snapshot_manifest(operation_id=uuid4(), project_id=task.project_id,
        task_id=task.id, attempt_id=attempt.id, source_revision=attempt.base_sha,
        root_path=source, entries=entries, created_at=datetime.now(UTC))
    attempt = attempt.model_copy(update={'input_manifest_hash': manifest.manifest_hash})
    candidates = (feedback, *(compact_repair_items(feedback, cap) for cap in (80, 40, 16)))
    shared = LocalRuntimeFactory(assets, execution_backend='linux_docker')
    try:
        await shared.ready(root)
        runtime = SimpleNamespace(shared=shared, conductor=SimpleNamespace(_cancel=CancellationToken()))
        async def counter(payload):
            return await ProjectRuntime._context_tokens(runtime, payload, for_review=True)
        context = None
        for items in candidates:
            candidate = await ContextProvider(manifest, previous_attempt_items=items,
                token_counter=counter).build(task, attempt,
                    ContextBudget(input_limit=Settings().context.worker_input_tokens))
            print('candidate', [f.path for f in candidate.file_items],
                len(candidate.previous_attempt_items), 'charged', candidate.estimated_tokens, flush=True)
            required = {f.path for f in tree.files if f.path.endswith('.py')
                and path_is_within_scope(f.path, task.write_scope) and not f.path.startswith('tests/')}
            if required.issubset(f.path for f in candidate.file_items) and len(candidate.previous_attempt_items) == len(items):
                context = candidate
                break
        if context is None:
            raise ValueError('source and failure do not fit')
        messages = reviewer_messages(context, worker_summary='Review the prior failed repair and provide actionable findings.',
            verification=None)
        schema = review_action_schema()
        schema['properties']['findings']['minItems'] = 1
        schema['required'] = [*schema.get('required', ()), 'findings']
        request = request.model_copy(update={'messages': messages, 'response_schema': schema,
            'context_hash': context.bundle_hash})
        bounded = await bound_local_request(request, Settings().context.worker_input_tokens,
            shared.count_input_tokens, CancellationToken())
        response = await shared.server.provider().complete(bounded.request, cancel=CancellationToken())
        (root / 'result.json').write_text(json.dumps({'context': context.model_dump(mode='json'),
            'request': bounded.request.model_dump(mode='json'), 'response': response.model_dump(mode='json')}, indent=2))
        print(response.content, flush=True)
    finally:
        db.close()
        await shared.close()


if __name__ == '__main__':
    asyncio.run(main())
