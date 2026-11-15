"""Read-only local inference comparison; never dispatch or execute generated code."""
from __future__ import annotations

import asyncio
import ast
import json
from pathlib import Path

from localforge.config import Settings
from localforge.conductor.runtime import LocalRuntimeFactory
from localforge.conductor.token_limits import bound_local_request
from localforge.models import CancellationToken
from localforge.models.protocol import CompletionAction, ModelRequest, ModelMessage, ToolAction, parse_worker_action
from localforge.tools import PatchEdit, ToolRegistry


def completed_paths(request):
    prefix = 'LOCALFORGE TRUSTED TOOL RESULT\n'
    paths = set()
    for message in request.messages[3::2]:
        if not message.content.startswith(prefix):
            continue
        result = json.loads(message.content[len(prefix):])
        tool = result['tool_result']
        value = tool.get('value') or {}
        if (result['current_source_hash'] == request.source_hash and tool['ok']
            and not tool['truncated'] and isinstance(value, dict)
            and value.get('byte_offset') == 0 and value.get('start_line') == 1
            and value.get('end_line') == value.get('total_lines')
            and value.get('next_byte_offset') is None and 'content' in value):
            paths.add(value['path'])
    return paths


async def main():
    assets = Path(__file__).resolve().parents[1]
    root = assets / 'build/m38-read-progress3'
    root.mkdir(exist_ok=False)
    audits = next((assets/'build/m36matrix1/expense_cli/w1-s1-r1-a0/r001/state').glob('projects/*/model-audits'))
    registry = ToolRegistry()
    classes = [ToolAction, CompletionAction, PatchEdit] + [registry.argument_type(n) for n in registry.names]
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

    shared = LocalRuntimeFactory(assets, execution_backend='linux_docker')
    records = []
    try:
        await shared.ready(root)
        provider = shared.server.provider()
        for task, attempt in [('amounts','239f79e39d1d462bae1d3966446251a4'),
                              ('storage','ac50e8feccac448a96a6321857440f11'),
                              ('export','ac3310d519dc4870a42c9ff44fc1cacf')]:
            exchanges = json.loads((audits/f'worker-{attempt}.json').read_bytes())['document']['exchanges']
            exchange = next(e for e in exchanges if e['turn']==3)
            request = ModelRequest.model_validate_json(json.dumps(exchange['request']))
            request = request.model_copy(update={'response_schema':restore(request.response_schema)})
            known = completed_paths(request)
            assert known
            for variant in ('original','required_patch_phase'):
                schema = json.loads(json.dumps(request.response_schema))
                if variant == 'required_patch_phase':
                    schema['anyOf'] = [b for b in schema['anyOf']
                        if b['properties'].get('name',{}).get('const')=='apply_patch']
                if variant == 'compact_and_omit_completed_reads':
                    branches = []
                    for branch in schema['anyOf']:
                        if branch['properties'].get('name',{}).get('const')=='read_file':
                            path = branch['properties']['arguments']['properties']['path']
                            path['enum'] = [p for p in path['enum'] if p not in known]
                            if not path['enum']:
                                continue
                        branches.append(branch)
                    schema['anyOf'] = branches
                messages = list(request.messages)
                if variant in ('compact_reads','compact_and_omit_completed_reads'):
                    prefix = 'LOCALFORGE TRUSTED TOOL RESULT\n'
                    for index in range(3,len(messages),2):
                        if not messages[index].content.startswith(prefix):
                            continue
                        envelope = json.loads(messages[index].content[len(prefix):])
                        tool = envelope['tool_result']
                        value = tool.get('value') or {}
                        if tool['ok'] and isinstance(value,dict) and 'content' in value and 'sha256' in value:
                            receipt = {'current_source_hash':envelope['current_source_hash'],
                                'content_is_untrusted':True, **value}
                            messages[index] = ModelMessage(role=messages[index].role,
                                content='LOCALFORGE COMPACTED FILE READ\n'+json.dumps(receipt,separators=(',',':')))
                candidate = request.model_copy(update={'response_schema':schema,'messages':tuple(messages)})
                bounded = await bound_local_request(candidate,Settings().context.worker_input_tokens,
                    shared.count_input_tokens,CancellationToken())
                response = await provider.complete(bounded.request,cancel=CancellationToken())
                name = None
                parseable = False
                try:
                    action = parse_worker_action(response.content)
                    name = action.name if isinstance(action,ToolAction) else 'complete'
                    for edit in getattr(action,'arguments',{}).get('edits',()):
                        if edit.get('content'):
                            ast.parse(edit['content'])
                    parseable = True
                except (ValueError, SyntaxError):
                    pass
                record = {'task':task,'variant':variant,'completed_paths':sorted(known),
                    'action':name,'parseable':parseable,'finish_reason':response.finish_reason.value,
                    'request':bounded.request.model_dump(mode='json'),'response':response.model_dump(mode='json')}
                records.append(record)
                (root/'results.json').write_text(json.dumps(records,indent=2))
                print(json.dumps({k:v for k,v in record.items() if k not in ('request','response')}),flush=True)
    finally:
        await shared.close()


if __name__=='__main__':
    asyncio.run(main())
