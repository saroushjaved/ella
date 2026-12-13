from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from uuid import uuid4

import pytest

from localforge.conductor.ipc import (
    ControlResponse,
    IPCConnectionTimeoutError,
    IPCError,
    IPCTimeoutError,
    IPCUnavailableError,
)
from localforge.mcp.server import TOOLS, MCPServer, ToolClient
from localforge.mcp.transport import (
    MAX_INPUT_BYTES,
    MessageError,
    decode,
    encode,
    serve,
)


def message(method, params=None, identifier=1):
    return {'jsonrpc': '2.0', 'id': identifier, 'method': method, 'params': params or {}}


def initialized(send=lambda msg: ControlResponse(operation_id=msg.operation_id, project_id=msg.project_id,
                                                  status='completed')):
    server = MCPServer(ToolClient(send))
    result = server.handle(message('initialize', {'protocolVersion': '2025-11-25',
        'clientInfo': {'name': 'tests', 'version': '1'}, 'capabilities': {}}))
    assert result['result']['capabilities'] == {'tools': {'listChanged': False}}
    server.handle({'jsonrpc': '2.0', 'method': 'notifications/initialized'})
    return server


def test_capabilities_and_exact_approved_tools():
    server = initialized()
    tools = server.handle(message('tools/list', identifier=2))['result']['tools']
    assert {tool['name'] for tool in tools} == {
        'localforge_create_project', 'localforge_plan_project', 'localforge_start', 'localforge_status',
        'localforge_get_task', 'localforge_get_failures', 'localforge_pause', 'localforge_resume', 'localforge_cancel'}
    for tool in tools:
        assert tool['inputSchema']['additionalProperties'] is False
        assert tool['annotations']['readOnlyHint'] == (tool['name'] in {
            'localforge_status', 'localforge_get_task', 'localforge_get_failures'})


def test_version_negotiation_and_initialization_gate():
    server = MCPServer(ToolClient(lambda _: pytest.fail('No domain calls before initialization')))
    assert server.handle(message('tools/list'))['error']['message'] == 'not_initialized'
    server.handle({'jsonrpc': '2.0', 'method': 'notifications/initialized'})
    assert not server.initialized
    result = server.handle(message('initialize', {'protocolVersion': '2099-01-01',
        'clientInfo': {'name': 'tests', 'version': '1'}, 'capabilities': {}}, identifier=2))
    assert result['result']['protocolVersion'] == '2025-11-25'
    assert server.handle(message('tools/list', identifier=3))['error']['message'] == 'not_initialized'
    assert server.handle(message('ping', identifier=4))['result'] == {}
    server.handle({'jsonrpc': '2.0', 'method': 'notifications/initialized'})
    assert server.handle(message('tools/list', identifier=5))['result']['tools']
    assert server.handle(message('initialize', identifier=6))['error']['message'] == 'already_initialized'


@pytest.mark.parametrize('bad', [None, True, False, [], {}, 1.2, '', 'x' * 129, 1 << 63])
def test_invalid_request_ids_never_execute(bad):
    server = initialized(lambda _: pytest.fail('Invalid IDs cannot execute'))
    assert server.handle(message('tools/call', {'name': 'localforge_start',
        'arguments': {'project_id': str(uuid4())}}, identifier=bad))['error']['code'] == -32600


@pytest.mark.parametrize('method', ['resources/read', 'prompts/get', 'shell/exec', 'sampling/createMessage', 'tasks/get'])
def test_unadvertised_methods_fail_closed(method):
    assert initialized().handle(message(method, identifier=2))['error']['code'] == -32601


def test_notifications_cannot_launch_jobs_or_cancel_conductor_work():
    server = initialized(lambda _: pytest.fail('Notifications cannot mutate'))
    for method in ('tools/call', 'notifications/cancelled', 'localforge_cancel'):
        assert server.handle({'jsonrpc': '2.0', 'method': method,
            'params': {'name': 'localforge_start', 'arguments': {'project_id': str(uuid4())}}}) is None


@pytest.mark.parametrize('name', list(TOOLS))
def test_tool_mapping_only_sends_typed_pipe_requests(name):
    sent = []
    project_id, task_id = uuid4(), uuid4()

    def send(msg):
        sent.append(msg)
        return ControlResponse(operation_id=msg.operation_id, project_id=msg.project_id,
            project_version=4, status='accepted' if msg.command in {'run', 'plan', 'resume'} else 'completed')

    arguments = ({'objective': 'Create a CLI', 'repo_path': 'D:\\Projects\\Existing'}
                 if name == 'localforge_create_project' else {'project_id': str(project_id)})
    if name == 'localforge_get_task':
        arguments['task_id'] = str(task_id)
    result = ToolClient(send).call(name, arguments)
    assert not result['isError']
    assert result['structuredContent']['project_version'] == 4
    command = TOOLS[name][1]
    assert sent[-1].command == command
    if command in {'run', 'plan', 'pause', 'resume', 'cancel'}:
        assert [msg.command for msg in sent] == ['status', command]
        assert sent[-1].expected_version == 4
    if command == 'init':
        assert sent[-1].arguments['create_repo'] is False
        assert sent[-1].arguments['enable_supervisor'] is False


@pytest.mark.parametrize('args', [
    {'project_id': 'bad'}, {'project_id': str(uuid4()), 'command': 'shell'},
    {'project_id': str(uuid4()), 'expected_version': True},
    {'project_id': str(uuid4()), 'expected_version': -1},
])
def test_invalid_tool_arguments_are_safe_tool_failures(args):
    result = ToolClient(lambda _: pytest.fail('Invalid args cannot execute')).call('localforge_start', args)
    assert result['isError'] and result['structuredContent']['error_type'] == 'invalid_arguments'


def test_explicit_operation_retry_requires_original_version_and_is_not_refetched():
    project, operation = uuid4(), uuid4()
    sent = []
    client = ToolClient(lambda msg: sent.append(msg) or ControlResponse(
        operation_id=msg.operation_id, project_id=msg.project_id, project_version=9, status='completed'))
    arguments = {'project_id': str(project), 'operation_id': str(operation)}
    assert client.call('localforge_resume', arguments)['structuredContent']['error_type'] == 'retry_version_required'
    assert not sent
    assert not client.call('localforge_resume', {**arguments, 'expected_version': 4})['isError']
    assert len(sent) == 1 and sent[0].expected_version == 4 and sent[0].operation_id == operation


@pytest.mark.parametrize('exc,expected', [(IPCConnectionTimeoutError('SECRET'), 'conductor_unavailable'),
    (IPCUnavailableError('SECRET'), 'conductor_unavailable'), (IPCTimeoutError('SECRET'), 'ipc_timeout'),
    (IPCError('SECRET'), 'ipc_protocol_error')])
def test_pipe_errors_never_retry_or_expose_exception(exc, expected):
    sent = []

    def fail(msg):
        sent.append(msg)
        raise exc

    operation = uuid4()
    result = ToolClient(fail).call('localforge_start', {'project_id': str(uuid4()),
        'operation_id': str(operation), 'expected_version': 4})
    assert len(sent) == 1 and result['isError']
    assert result['structuredContent']['error_type'] == expected
    assert result['structuredContent']['operation_id'] == str(operation)
    assert 'SECRET' not in json.dumps(result)


def test_duplicate_rpc_id_replays_without_mutation_and_changed_request_refuses():
    sent = []
    server = initialized(lambda msg: sent.append(msg) or ControlResponse(
        operation_id=msg.operation_id, project_id=msg.project_id, project_version=1, status='completed'))
    call = message('tools/call', {'name': 'localforge_start',
        'arguments': {'project_id': str(uuid4())}}, identifier='job')
    first = server.handle(call)
    assert server.handle(call) == first and len(sent) == 2
    changed = message('tools/call', {'name': 'localforge_cancel',
        'arguments': call['params']['arguments']}, identifier='job')
    assert server.handle(changed)['error']['message'] == 'request_id_conflict'
    assert len(sent) == 2


def test_response_identity_and_project_are_verified():
    client = ToolClient(lambda msg: ControlResponse(operation_id=uuid4(), project_id=msg.project_id, status='completed'))
    assert client.call('localforge_status', {'project_id': str(uuid4())})['isError']


def test_retired_request_cache_never_reexecutes_and_session_limit_blocks(monkeypatch):
    import localforge.mcp.server as module
    monkeypatch.setattr(module, 'MAX_CACHE_BYTES', 1)
    server = initialized(lambda _: pytest.fail('Retired request must not execute'))
    ping = message('ping', identifier=2)
    assert server.handle(ping)['result'] == {}
    assert server.handle(ping)['error']['message'] == 'request_id_retired'
    monkeypatch.setattr(module, 'MAX_SESSION_REQUESTS', len(server.seen))
    assert server.handle(message('ping', identifier=3))['error']['message'] == 'session_request_limit'


def test_unknown_tool_and_backend_exception_are_redacted():
    server = initialized(lambda _: (_ for _ in ()).throw(RuntimeError('SECRET_CREDENTIAL')))
    assert server.handle(message('tools/call', {'name': 'shell', 'arguments': {}}, identifier=2))['error']['code'] == -32602
    response = server.handle(message('tools/call', {'name': 'localforge_status',
        'arguments': {'project_id': str(uuid4())}}, identifier=3))
    assert response['error']['message'] == 'internal_error' and 'SECRET' not in json.dumps(response)
    client = ToolClient(lambda msg: ControlResponse(operation_id=msg.operation_id, project_id=uuid4(), status='completed'))
    assert client.call('localforge_status', {'project_id': str(uuid4())})['isError']


def test_large_result_preserves_receipt_without_exceeding_stdio_bound():
    operation = uuid4()
    document = {'status': 'completed', 'operation_id': str(operation), 'result': {'value': '\x7f' * 180_000}}
    result = ToolClient.result(document)
    assert result['structuredContent']['operation_id'] == str(operation)
    assert result['structuredContent']['details_omitted']
    assert not result['isError']
    encode({'jsonrpc': '2.0', 'id': 1, 'result': result})


@pytest.mark.parametrize('raw', [b'[]\n', b'{"a":1,"a":2}\n', b'{"v":NaN}\n',
    b'{"v":Infinity}\n', b'\xff\n', b'{"v":"\\ud800"}\n', b'{}',
    b'{"v":' + b'[' * 30 + b'0' + b']' * 30 + b'}\n'])
def test_invalid_stdio_frames(raw):
    with pytest.raises(MessageError):
        decode(raw)


def test_parse_error_resynchronizes_and_oversized_frame_closes():
    writer = io.BytesIO()
    serve(io.BytesIO(b'bad\n' + encode(message('ping', identifier=2))), writer, initialized().handle)
    values = [json.loads(line) for line in writer.getvalue().splitlines()]
    assert values[0]['error']['code'] == -32700 and values[1]['result'] == {}
    writer = io.BytesIO()
    serve(io.BytesIO(b'x' * (MAX_INPUT_BYTES + 2) + b'\n'), writer,
          lambda _: pytest.fail('Oversized input cannot execute'))
    assert len(writer.getvalue().splitlines()) == 1


def test_stdio_subprocess_only_writes_json_rpc_and_eof_exits(tmp_path):
    if os.name != 'nt':
        pytest.skip('Windows current-user endpoint')
    initialize = message('initialize', {'protocolVersion': '2025-11-25',
        'clientInfo': {'name': 'tests', 'version': '1'}, 'capabilities': {}})
    inputs = b''.join([encode(initialize), encode({'jsonrpc': '2.0', 'method': 'notifications/initialized'}),
                      encode(message('tools/list', identifier=2))])
    state = tmp_path / 'never-created'
    child = subprocess.run([sys.executable, '-I', '-m', 'localforge.mcp.server', '--state-root', str(state)],
                           input=inputs, capture_output=True, timeout=15)
    assert child.returncode == 0
    lines = [json.loads(line) for line in child.stdout.splitlines()]
    assert len(lines) == 2 and len(lines[-1]['result']['tools']) == 9
    assert child.stderr == b'' and not state.exists()


def test_stdio_subprocess_crosses_native_authenticated_pipe(tmp_path):
    from localforge.conductor.ipc import NamedPipeServer
    from localforge.conductor.owner_lock import StateRootOwner
    if os.name != 'nt':
        pytest.skip('Windows current-user endpoint')
    project = uuid4()
    sent = []

    def handle(msg):
        sent.append(msg)
        return ControlResponse(operation_id=msg.operation_id, project_id=msg.project_id,
            project_version=7, status='completed', result={'safe_marker': 'native_pipe'})

    state = tmp_path / 'state'
    pipe = NamedPipeServer(StateRootOwner(state).pipe_endpoint, handle)
    pipe.start()
    try:
        inputs = b''.join([encode(message('initialize', {'protocolVersion': '2025-11-25',
            'clientInfo': {'name': 'tests', 'version': '1'}, 'capabilities': {}})),
            encode({'jsonrpc': '2.0', 'method': 'notifications/initialized'}),
            encode(message('tools/call', {'name': 'localforge_status',
                'arguments': {'project_id': str(project)}}, identifier=2))])
        child = subprocess.run([sys.executable, '-I', '-m', 'localforge.mcp.server',
            '--state-root', str(state)], input=inputs, capture_output=True, timeout=15)
        assert child.returncode == 0 and child.stderr == b''
        response = json.loads(child.stdout.splitlines()[-1])['result']
        assert not response['isError'] and response['structuredContent']['result']['safe_marker'] == 'native_pipe'
        assert len(sent) == 1 and sent[0].project_id == project and sent[0].command == 'status'
        assert not state.exists()
    finally:
        pipe.close()
