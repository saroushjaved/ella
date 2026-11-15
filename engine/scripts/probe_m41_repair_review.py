"""One retained-frame local review; never dispatch model actions or run code."""
import asyncio
import json
from pathlib import Path
from uuid import uuid4

from localforge.conductor.runtime import LocalRuntimeFactory
from localforge.conductor.token_limits import bound_local_request
from localforge.config import Settings
from localforge.models import CancellationToken
from localforge.models.protocol import ModelRequest, parse_review_action


async def main():
    assets = Path(__file__).resolve().parents[1]
    root = assets / 'build/m41-review-probe4'
    root.mkdir(exist_ok=False)
    audit = next((assets / 'build/m40candidate2/expense_cli/w1-s1-r1-a0/r001/state').glob(
        'projects/*/model-audits/reviewer-f4be541b1d9a48a597dcebd6df7bb3b2.json'))
    exchange = json.loads(audit.read_bytes())['document']['exchanges'][0]
    request = ModelRequest.model_validate_json(json.dumps(exchange['request']))
    schema = json.loads(json.dumps(request.response_schema))
    assert schema['properties']['findings']['minItems'] == 1
    schema['properties']['verdict'] = {'type': 'string', 'const': 'repair'}
    request = request.model_copy(update={'call_id': uuid4(), 'response_schema': schema,
        'max_output_tokens': 2048})
    shared = LocalRuntimeFactory(assets, settings=Settings.from_toml(
        assets / 'docs/linux-executor-9b-qualification.toml'), execution_backend='linux_docker',
        allow_unqualified_model_profile=True, port=8083)
    try:
        await shared.ready(root)
        bounded = await bound_local_request(request, 5888, shared.count_input_tokens, CancellationToken())
        response = await shared.server.provider().complete(bounded.request, cancel=CancellationToken())
        (root / 'exchange.json').write_text(json.dumps({'request': bounded.request.model_dump(mode='json'),
            'response': response.model_dump(mode='json'), 'diagnostic_only': True}, indent=2))
        action = parse_review_action(response.content)
        assert action.verdict.value != 'repair' or action.findings
        result = {'diagnostic_only': True, 'model_calls': 1, 'cloud_calls': 0,
            'verdict': action.verdict.value, 'findings': len(action.findings),
            'latency_ms': response.usage.latency_ms, 'output_tokens': response.usage.output_tokens}
        (root / 'result.json').write_text(json.dumps(result, indent=2))
        print(json.dumps(result), flush=True)
    finally:
        await shared.close()


if __name__ == '__main__':
    asyncio.run(main())
