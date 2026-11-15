"""Measure three retained failure frames with current guidance; dispatch no actions."""
from __future__ import annotations

import argparse
import ast
import asyncio
import hashlib
import json
from pathlib import Path
from uuid import uuid4

from localforge.agents.prompts import WORKER_PROMPT_VERSION, worker_system_prompt
from localforge.benchmarks.harness import implementation_hash
from localforge.config import Settings
from localforge.conductor.runtime import LocalRuntimeFactory
from localforge.conductor.token_limits import bound_local_request
from localforge.errors import UnchangedPatchError
from localforge.models import CancellationToken
from localforge.models.protocol import ModelMessage, ModelRequest, ToolAction, parse_worker_action
from localforge.tools import ApplyPatchArguments, ToolRegistry
from localforge.tools.executor import ToolExecutor


async def run(root: Path):
    assets = Path(__file__).resolve().parents[1]
    qualification = json.loads((assets / 'logs/m11-v43-qualification-20261101.json').read_bytes())
    if (qualification['implementation_sha256'] != implementation_hash()
        or qualification['application_qualification'] != 'passed'):
        raise ValueError('current_application_qualification_required')
    root = root.resolve()
    if not root.is_relative_to(assets / 'build'):
        raise ValueError('replay_root_outside_build')
    root.mkdir(exist_ok=False)
    diagnosis = json.loads((assets / 'logs/m11-v42-url-failure-diagnosis-20261101.json').read_bytes())
    settings = Settings.from_toml(assets / 'docs/linux-executor-9b-qualification.toml')
    shared = LocalRuntimeFactory(assets, settings=settings, execution_backend='linux_docker',
        allow_unqualified_model_profile=True, port=8083)
    records = []
    try:
        await shared.ready(root)
        for frame in diagnosis['repository_attempts']:
            path = assets / frame['audit_path']
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != frame['audit_sha256']:
                raise ValueError('retained_frame_changed')
            exchange = json.loads(raw)['document']['exchanges'][-1]
            request = ModelRequest.model_validate_json(json.dumps(exchange['request']))
            messages = [request.messages[0].model_copy(update={
                'content': worker_system_prompt(ToolRegistry())})]
            for message in request.messages[1:]:
                content = message.content
                prefix = 'LOCALFORGE TRUSTED TOOL RESULT\n'
                if content.startswith(prefix):
                    document = json.loads(content[len(prefix):])
                    result = document['tool_result']
                    if (result.get('error_class') == 'patch_rejected'
                        and (result.get('stderr') or '').startswith('The patch leaves file contents unchanged.')):
                        result['stderr'] = ToolExecutor._safe_error_message(UnchangedPatchError('unchanged'))
                        content = prefix + json.dumps(document, sort_keys=True, separators=(',', ':'))
                messages.append(ModelMessage(role=message.role, content=content))
            request = request.model_copy(update={'call_id': uuid4(), 'messages': tuple(messages),
                'prompt_version': WORKER_PROMPT_VERSION})
            bounded = await bound_local_request(request, settings.context.worker_input_tokens,
                shared.count_input_tokens, CancellationToken())
            # Exactly one inference per retained attempt; no retries or tool execution.
            response = await shared.server.provider().complete(bounded.request, cancel=CancellationToken())
            action_name, changed, error = None, [], None
            try:
                action = parse_worker_action(response.content)
                action_name = action.name if isinstance(action, ToolAction) else 'complete'
                if action_name == 'apply_patch':
                    patch = ApplyPatchArguments.model_validate_json(json.dumps(action.arguments))
                    for edit in patch.edits:
                        if edit.content is not None:
                            ast.parse(edit.content)
                            changed.append(hashlib.sha256(edit.content.encode()).hexdigest() != edit.preimage_sha256)
            except Exception as exc:
                error = type(exc).__name__
            record = {'attempt_ordinal': frame['ordinal'], 'action': action_name,
                'changed_replacements': changed, 'parse_or_syntax_error': error,
                'finish_reason': response.finish_reason.value, 'dispatched': False,
                'request': bounded.request.model_dump(mode='json'),
                'response': response.model_dump(mode='json')}
            records.append(record)
            (root / 'results.json').write_text(json.dumps(records, indent=2) + '\n')
            print(json.dumps({key: value for key, value in record.items()
                if key not in {'request', 'response'}}), flush=True)
    finally:
        await shared.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    asyncio.run(run(parser.parse_args().root))
