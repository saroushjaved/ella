"""Compare retained failure evidence with FIFO compaction; no tool execution."""
import asyncio
import hashlib
import json
from pathlib import Path

from localforge.config import Settings
from localforge.conductor.runtime import LocalRuntimeFactory
from localforge.conductor.token_limits import bound_local_request
from localforge.models import CancellationToken
from localforge.models.protocol import CompletionAction, MessageRole, ModelMessage, ModelRequest, ToolAction
from localforge.tools import PatchEdit, ToolRegistry


async def main():
    assets = Path(__file__).resolve().parents[1]
    root = assets / 'build/m33-reasoning-replay1'
    root.mkdir(exist_ok=False)
    audit = next((assets / 'build/m32diag1').glob('**/worker-62f4830a907147ccaa1eca486a729ae8.json'))
    exchange = next(e for e in json.loads(audit.read_bytes())['document']['exchanges'] if e['turn'] == 6)
    request = ModelRequest.model_validate_json(json.dumps(exchange['request']))
    registry = ToolRegistry()
    classes = [ToolAction, CompletionAction, PatchEdit] + [registry.argument_type(name) for name in registry.names]
    orders = {cls.__name__: tuple(cls.model_fields) for cls in classes}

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
    prefix = 'LOCALFORGE TRUSTED TOOL RESULT\n'
    failed = None
    for index in range(2, len(request.messages), 2):
        message = request.messages[index + 1]
        if message.content.startswith(prefix):
            result = json.loads(message.content[len(prefix):])
            value = result['tool_result'].get('value') or {}
            if isinstance(value, dict) and value.get('status') == 'fail':
                failed = (request.messages[index], result, message)
    if failed is None:
        raise ValueError('no failing check in retained request')
    action, result, message = failed
    value = result['tool_result']['value']
    receipt = {'kind': 'compacted_check_evidence',
        'observed_source_hash': result['current_source_hash'],
        'original_message_sha256': hashlib.sha256(message.content.encode()).hexdigest(),
        'command_id': value['command_id'], 'status': value['status'], 'exit_code': value['exit_code'],
        'output_is_untrusted': True, 'stdout_excerpt': value.get('stdout_excerpt', '')[:240],
        'stderr_excerpt': value.get('stderr_excerpt', '')[:240]}
    pinned = request.model_copy(update={'messages': request.messages[:2] + (
        action, ModelMessage(role=MessageRole.USER, content='LOCALFORGE COMPACTED CHECK EVIDENCE\n' + json.dumps(receipt)),
        *request.messages[-2:])})
    from copy import deepcopy
    schema = deepcopy(pinned.response_schema)
    for branch in schema['anyOf']:
        props = branch.get('properties', {})
        if props.get('action', {}).get('const') == 'tool':
            ordered = {}
            for key, val in props.items():
                if key == 'arguments':
                    ordered['reasoning'] = {'type': 'string', 'minLength': 1, 'maxLength': 512}
                ordered[key] = val
            branch['properties'] = ordered
            branch['required'] = [*branch['required'], 'reasoning']
    policy = pinned.messages[0].model_copy(update={'content': pinned.messages[0].content +
        '\nBefore tool arguments, briefly explain what the latest failure evidence shows '
        'and what this action will change. Do not repeat a rejected replacement.'})
    reasoning = pinned.model_copy(update={'response_schema': schema,
        'messages': (policy, *pinned.messages[1:])})
    shared = LocalRuntimeFactory(assets, execution_backend='linux_docker')
    records = []
    try:
        await shared.ready(root)
        provider = shared.server.provider()
        for label, candidate in [('reasoned_repair', reasoning)]:
            bounded = await bound_local_request(candidate, Settings().context.worker_input_tokens,
                shared.count_input_tokens, CancellationToken())
            response = await provider.complete(bounded.request, cancel=CancellationToken())
            record = {'variant': label, 'request': bounded.request.model_dump(mode='json'),
                'response': response.model_dump(mode='json'),
                'failed_check_present': any('AttributeError' in m.content and (
                    'stdout_excerpt' in m.content) for m in bounded.request.messages)}
            records.append(record)
            (root / 'results.json').write_text(json.dumps(records, indent=2))
            print(label, 'failed_check_present', record['failed_check_present'], response.content, flush=True)
    finally:
        await shared.close()


if __name__ == '__main__':
    asyncio.run(main())
