"""Read-only inference replay: never dispatch tools or execute generated code."""
import asyncio
import ast
import json
import re
from pathlib import Path

from localforge.config import Settings
from localforge.errors import ActionValidationError
from localforge.conductor.runtime import LocalRuntimeFactory
from localforge.conductor.token_limits import bound_local_request
from localforge.models import CancellationToken
from localforge.models.protocol import ModelRequest, parse_worker_action


async def main():
    assets = Path(__file__).resolve().parents[1]
    root = assets / 'build/m32-replay2'
    root.mkdir(exist_ok=False)
    shared = LocalRuntimeFactory(assets, execution_backend='linux_docker')
    records = []
    try:
        await shared.ready(root)
        provider = shared.server.provider()
        for cohort in ('m30diag1', 'm31diag1'):
            candidates = (assets / 'build' / cohort).glob('**/model-audits/worker-*.json')
            exchange = next(e for path in candidates
                for e in json.loads(path.read_bytes())['document']['exchanges']
                if e.get('response') and e['response']['finish_reason'] == 'length')
            request = ModelRequest.model_validate_json(json.dumps(exchange['request']))
            # Evidence canonicalization sorts object keys, including schema
            # properties. Restore the live declaration order for faithful replay.
            orders = {
                'ToolAction': ('schema_version', 'action', 'name', 'arguments'),
                'ApplyPatchArguments': ('schema_version', 'expected_source_hash', 'edits'),
                'PatchEdit': ('schema_version', 'operation', 'path', 'preimage_sha256', 'content'),
            }
            def restore(node):
                if isinstance(node, list):
                    return [restore(v) for v in node]
                if not isinstance(node, dict):
                    return node
                result = {k: restore(v) for k, v in node.items()}
                if result.get('title') in orders and 'properties' in result:
                    props = result['properties']
                    result['properties'] = {k: props[k] for k in orders[result['title']] if k in props}
                return result
            request = request.model_copy(update={'response_schema': restore(request.response_schema)})
            bounded = await bound_local_request(request, Settings().context.worker_input_tokens,
                shared.count_input_tokens, CancellationToken())
            for penalty in (1.0, 1.05, 1.1):
                provider.provider_options.update(repeat_penalty=penalty, repeat_last_n=256)
                response = await provider.complete(bounded.request, cancel=CancellationToken())
                parsed = False
                try:
                    action = parse_worker_action(response.content)
                    for edit in action.arguments.get('edits', ()):
                        if edit.get('content'):
                            ast.parse(edit['content'])
                    parsed = True
                except (ActionValidationError, ValueError, SyntaxError, AttributeError):
                    pass
                record = {'cohort': cohort, 'repeat_penalty': penalty,
                    'finish_reason': response.finish_reason.value, 'parseable': parsed,
                    'output_tokens': response.usage.output_tokens,
                    'numeric_repetition': bool(re.search(r'(\d)\1{30}', response.content)),
                    'request': bounded.request.model_dump(mode='json'),
                    'response': response.model_dump(mode='json')}
                records.append(record)
                (root / 'results.json').write_text(json.dumps(records, indent=2))
                print(json.dumps({k: v for k, v in record.items()
                    if k not in {'request', 'response'}}), flush=True)
    finally:
        await shared.close()


if __name__ == '__main__':
    asyncio.run(main())
