"""Remove redundant hash copying without relaxing read integrity or model caps."""
import asyncio
import hashlib

from localforge.models import CancellationToken, LlamaCppEndpoint, build_llama_provider
from tests.m4.test_tool_executor import _execute, _setup
from tests.m5.test_provider import RecordingTransport, _raw_response, _request
from tests.m11.test_worker_grammar import tool_branch


def test_generated_reads_use_source_binding_broker_keeps_explicit_hash_guard(tmp_path):
    _, workspace, executor, session = _setup(tmp_path)
    schema = asyncio.run(executor.response_schema(session, allow_completion=False))
    args = tool_branch(schema, 'read_file')['properties']['arguments']
    assert args['properties']['expected_sha256'] == {'type': 'null', 'const': None}
    assert 'expected_sha256' not in args['required']
    rejected = _execute(executor, session, 'read_file',
        {'path': 'src/app.py', 'expected_sha256': '0' * 64})
    assert not rejected.ok and rejected.error_class == 'stale_source'
    read = _execute(executor, session, 'read_file', {'path': 'src/app.py'})
    assert read.ok and read.value['sha256'] == hashlib.sha256(
        (workspace / 'src/app.py').read_bytes()).hexdigest()
    assert 'src/app.py' in args['properties']['path']['enum']


def test_local_repetition_control_preserves_temperature_output_and_schema():
    transport = RecordingTransport(_raw_response())
    provider = build_llama_provider(LlamaCppEndpoint(model='local-model',
        bearer_token='0123456789abcdef'), transport=transport)
    request = _request()
    asyncio.run(provider.complete(request, cancel=CancellationToken()))
    body = transport.posts[0][2]
    assert body['repeat_penalty'] == 1.05 and body['repeat_last_n'] == 256
    assert body['temperature'] == request.temperature == 0
    assert body['max_tokens'] == request.max_output_tokens
    assert body['response_format']['json_schema']['schema'] == request.response_schema
    assert body['cache_prompt'] is False
