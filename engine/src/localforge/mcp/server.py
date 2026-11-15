"""Nine approved tools, no host execution or direct state/repository access."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import (
    UUID4,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
)

from localforge.conductor.ipc import (
    ControlRequest,
    ControlResponse,
    IPCConnectionTimeoutError,
    IPCError,
    IPCTimeoutError,
    IPCUnavailableError,
    request,
)
from localforge.conductor.owner_lock import StateRootOwner
from localforge.config import ProjectBudgetOverride
from localforge.mcp.transport import MessageError, encode, error, serve

PROTOCOL_VERSION = '2025-11-25'
MAX_SESSION_REQUESTS = 4096
MAX_CACHE_BYTES = 4 * 1024 * 1024


class Arguments(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, frozen=True)


class Mutation(Arguments):
    operation_id: UUID4 | None = None
    expected_version: int | None = Field(default=None, ge=0, le=(1 << 63) - 1)


class Create(Mutation):
    objective: str = Field(min_length=1, max_length=16_384)
    repo_path: str = Field(min_length=1, max_length=4096)
    profile: Literal['python_cli', 'fastapi'] = 'python_cli'
    allow_supervisor: bool = False
    budget_override: ProjectBudgetOverride | None = None

    @field_validator('objective', 'repo_path')
    @classmethod
    def plain_text(cls, value):
        if '\x00' in value or not value.strip():
            raise ValueError('nonempty_plain_text_required')
        return value


class Project(Arguments):
    project_id: UUID4


class ProjectMutation(Mutation):
    project_id: UUID4


class Task(Project):
    task_id: UUID4


class Failures(Project):
    limit: int = Field(default=20, ge=1, le=100)


# Fixed mappings cannot be changed by client/repository text.
TOOLS = {
    'localforge_create_project': (Create, 'init', 'Admit an existing clean Python repository.'),
    'localforge_plan_project': (ProjectMutation, 'plan', 'Queue a local plan; observe its operation via status.'),
    'localforge_start': (ProjectMutation, 'run', 'Queue verified local work after safe recovery.'),
    'localforge_status': (Project, 'status', 'Read bounded project status and operation summaries.'),
    'localforge_get_task': (Task, 'inspect', 'Inspect one project-owned task without raw prompts.'),
    'localforge_get_failures': (Failures, 'failures', 'Read bounded typed failures and safe artifact references.'),
    'localforge_pause': (ProjectMutation, 'pause', 'Pause project work after draining active operations.'),
    'localforge_resume': (ProjectMutation, 'resume', 'Recover safe work; refuse ambiguous publication or billing.'),
    'localforge_cancel': (ProjectMutation, 'cancel', 'Cancel project work; completion means prior work has drained.'),
}


class ToolClient:
    def __init__(self, send: Callable[[ControlRequest], ControlResponse]) -> None:
        self.send = send

    def _send(self, message):
        response = ControlResponse.model_validate_json(self.send(message).model_dump_json())
        if response.operation_id != message.operation_id:
            raise IPCError('response_identity_mismatch')
        if message.project_id is not None and response.project_id != message.project_id:
            raise IPCError('response_project_mismatch')
        return response

    def call(self, name: str, arguments: dict) -> dict:
        model, command, _ = TOOLS[name]
        try:
            args = model.model_validate_json(json.dumps(arguments, allow_nan=False))
        except (ValidationError, ValueError):
            return self.result({'status': 'failed', 'error_type': 'invalid_arguments'})
        operation_id = getattr(args, 'operation_id', None) or uuid4()
        project_id = getattr(args, 'project_id', None)
        version = getattr(args, 'expected_version', None)
        mutation = command in {'plan', 'run', 'pause', 'resume', 'cancel'}
        if command == 'init' and version is not None:
            return self.result({'status': 'failed', 'error_type': 'invalid_arguments'})
        if mutation and args.operation_id is not None and version is None:
            return self.result({'status': 'failed', 'error_type': 'retry_version_required',
                                'operation_id': str(operation_id)})
        payload = {}
        if command == 'init':
            payload = {'repository': args.repo_path, 'objective': args.objective, 'profile': args.profile,
                       'enable_supervisor': args.allow_supervisor, 'create_repo': False}
            if args.budget_override is not None:
                payload['budget_override'] = args.budget_override.model_dump(mode='json')
        elif name == 'localforge_get_task':
            payload = {'task_id': str(args.task_id)}
        elif name == 'localforge_get_failures':
            payload = {'limit': args.limit}
        try:
            if mutation and version is None:
                status = self._send(ControlRequest(operation_id=uuid4(), command='status', project_id=project_id))
                if status.status == 'failed':
                    return self.result(status.model_dump(mode='json'))
                version = status.project_version
            message = ControlRequest(operation_id=operation_id, command=command,
                project_id=project_id, expected_version=version, arguments=payload)
            response = self._send(message)
        except (IPCConnectionTimeoutError, IPCUnavailableError):
            return self.result({'status': 'failed', 'error_type': 'conductor_unavailable',
                'operation_id': str(operation_id), 'expected_version': version})
        except IPCTimeoutError:
            return self.result({'status': 'unknown', 'error_type': 'ipc_timeout',
                'operation_id': str(operation_id), 'project_id': str(project_id or operation_id),
                'expected_version': version, 'next_action': 'Inspect or retry the exact operation; do not issue a replacement mutation.'})
        except (IPCError, ValueError):
            return self.result({'status': 'unknown', 'error_type': 'ipc_protocol_error',
                'operation_id': str(operation_id), 'expected_version': version})
        return self.result(response.model_dump(mode='json'))

    @staticmethod
    def result(document):
        summary = {key: document[key] for key in (
            'status', 'operation_id', 'project_id', 'project_version', 'expected_version', 'error_type'
        ) if key in document}
        result = {'content': [{'type': 'text', 'text': json.dumps(summary, ensure_ascii=True, allow_nan=False)}],
                  'structuredContent': document, 'isError': document['status'] in {'failed', 'unknown'}}
        try:
            encode({'jsonrpc': '2.0', 'id': 'x' * 128, 'result': result})
        except MessageError:
            summary['details_omitted'] = True
            result['structuredContent'] = summary
        return result


class MCPServer:
    def __init__(self, client: ToolClient) -> None:
        self.client = client
        self.initializing = False
        self.initialized = False
        self.seen = {}
        self.cache = OrderedDict()
        self.cache_bytes = 0

    def handle(self, message: dict) -> dict | None:
        identifier = message.get('id')
        valid_id = type(identifier) is int and -(1 << 63) <= identifier < (1 << 63)
        valid_id |= type(identifier) is str and 1 <= len(identifier) <= 128
        notification = 'id' not in message
        if (message.get('jsonrpc') != '2.0' or type(message.get('method')) is not str
            or set(message) - {'jsonrpc', 'id', 'method', 'params'} or (not notification and not valid_id)):
            return error(None, -32600, 'invalid_request')
        params = message.get('params', {})
        if type(params) is not dict:
            return None if notification else error(identifier, -32602, 'invalid_params')
        if notification:
            if (message['method'] == 'notifications/initialized' and self.initializing
                and not set(params) - {'_meta'}):
                self.initialized = True
            # Never perform a tool mutation from a notification. A transport
            # cancellation cannot cancel already accepted conductor work.
            return None
        key = (type(identifier).__name__, identifier)
        try:
            digest = hashlib.sha256(encode(message)).digest()
        except MessageError:
            return error(identifier, -32600, 'request_too_large')
        if key in self.seen:
            if self.seen[key] != digest:
                return error(identifier, -32600, 'request_id_conflict')
            return self.cache.get(key, error(identifier, -32600, 'request_id_retired'))
        if len(self.seen) >= MAX_SESSION_REQUESTS:
            return error(identifier, -32003, 'session_request_limit')
        self.seen[key] = digest
        try:
            result = self._dispatch(message['method'], params)
            response = {'jsonrpc': '2.0', 'id': identifier, 'result': result}
        except RPCError as exc:
            response = error(identifier, exc.code, exc.safe_message)
        except Exception:  # noqa: BLE001 - never expose backend exceptions or client data
            response = error(identifier, -32603, 'internal_error')
        size = len(encode(response))
        self.cache[key] = response
        self.cache_bytes += size
        while self.cache_bytes > MAX_CACHE_BYTES:
            _, old = self.cache.popitem(last=False)
            self.cache_bytes -= len(encode(old))
        return response

    def _dispatch(self, method, params):
        if method == 'ping':
            if params:
                raise RPCError(-32602, 'invalid_params')
            return {}
        if method == 'initialize':
            if self.initializing or self.initialized:
                raise RPCError(-32600, 'already_initialized')
            if (set(params) - {'protocolVersion', 'capabilities', 'clientInfo', '_meta'}
                or type(params.get('protocolVersion')) is not str
                or type(params.get('capabilities')) is not dict
                or type(params.get('clientInfo')) is not dict
                or not all(type(params['clientInfo'].get(k)) is str and
                           1 <= len(params['clientInfo'][k]) <= 256 for k in ('name', 'version'))):
                raise RPCError(-32602, 'invalid_params')
            self.initializing = True
            return {'protocolVersion': PROTOCOL_VERSION, 'capabilities': {'tools': {'listChanged': False}},
                'serverInfo': {'name': 'localforge', 'version': '0.1.0.dev0'},
                'instructions': 'Use only after user authorization. Accepted operations are queued, not completed. Observe status; explicitly pause/cancel project work.'}
        if not self.initialized:
            raise RPCError(-32002, 'not_initialized')
        if method == 'tools/list':
            if set(params) - {'_meta'}:
                raise RPCError(-32602, 'invalid_params')
            return {'tools': [{'name': name, 'description': description, 'inputSchema': model.model_json_schema(),
                'annotations': {'readOnlyHint': command in {'status', 'inspect', 'failures'},
                    'destructiveHint': command == 'cancel', 'openWorldHint': command in {'init', 'plan', 'run', 'resume'},
                    'idempotentHint': command in {'status', 'inspect', 'failures'}}}
                for name, (model, command, description) in TOOLS.items()]}
        if method == 'tools/call':
            if (set(params) - {'name', 'arguments', '_meta'} or type(params.get('name')) is not str
                or params['name'] not in TOOLS or type(params.get('arguments', {})) is not dict):
                raise RPCError(-32602, 'invalid_tool_call')
            return self.client.call(params['name'], params.get('arguments', {}))
        raise RPCError(-32601, 'method_not_found')


class RPCError(Exception):
    def __init__(self, code, safe_message):
        self.code, self.safe_message = code, safe_message


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='LocalForge current-user stdio MCP server')
    parser.add_argument('--state-root', type=Path, required=True)
    args = parser.parse_args(argv)
    # Constructor computes a pipe identity only: no ownership acquisition,
    # directory creation, state opening or subprocess launch.
    try:
        endpoint = StateRootOwner(args.state_root.resolve()).pipe_endpoint
        server = MCPServer(ToolClient(lambda message: request(endpoint, message)))
        serve(sys.stdin.buffer, sys.stdout.buffer, server.handle)
        return 0
    except (OSError, IPCError, ValueError):
        print('localforge_mcp_transport_failed', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
