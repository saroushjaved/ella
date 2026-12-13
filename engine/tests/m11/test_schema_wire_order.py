"""The local grammar must choose the tool and patch target before content."""

import asyncio
import json

from localforge.conductor.token_limits import bound_local_request
from localforge.models import CancellationToken, OpenAICompatibleProvider
from localforge.models.openai_compatible import AsyncHttpJsonTransport
from localforge.tools import ToolRegistry
from tests.m5.test_provider import _raw_response, _request


def test_bounded_provider_wire_preserves_action_and_patch_decision_order():
    class CaptureTransport(AsyncHttpJsonTransport):
        async def _request(self, method, url, headers, body, limit):
            self.document = json.loads(body)
            return _raw_response()

    schema = ToolRegistry().worker_response_schema(allow_completion=True,
        source_hash='a' * 64, existing_file_hashes={'src/app.py': 'b' * 64},
        write_scope=('src',))
    request = _request().model_copy(update={'response_schema': schema})
    transport = CaptureTransport()
    provider = OpenAICompatibleProvider(base_url='http://127.0.0.1:8080/v1',
        model='local-model', transport=transport)

    async def scenario():
        async def count(messages):
            return 10
        bounded = await bound_local_request(request, 100, count, CancellationToken())
        await provider.complete(bounded.request, cancel=CancellationToken())

    asyncio.run(scenario())
    wire = transport.document['response_format']['json_schema']['schema']
    assert wire == schema  # Ordering must not change the validation contract.
    for branch in wire['anyOf']:
        if branch['properties']['action']['const'] == 'tool':
            fields = list(branch['properties'])
            assert fields.index('name') < fields.index('arguments')
    for branch in wire['$defs']['PatchEdit']['anyOf']:
        fields = list(branch['properties'])
        assert fields.index('operation') < fields.index('content')
        assert fields.index('path') < fields.index('content')
        assert fields.index('preimage_sha256') < fields.index('content')
