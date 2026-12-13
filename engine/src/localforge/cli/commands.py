"""Typed CLI client: state and Git writes belong to the conductor process."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from uuid import UUID, uuid4

from localforge.conductor.ipc import (
    ControlRequest,
    IPCConnectionTimeoutError,
    IPCError,
    IPCTimeoutError,
    IPCUnavailableError,
    request,
)
from localforge.conductor.owner_lock import StateRootOwner
from localforge.config import Settings
from localforge.errors import LocalForgeError
from localforge.serialization import canonical_json_bytes


def add_commands(commands) -> None:
    for name in ('init', 'build', 'plan', 'run', 'status', 'inspect', 'failures',
                 'pause', 'resume', 'cancel', 'report'):
        command = commands.add_parser(name)
        command.add_argument('--state-root', type=Path)
        command.add_argument('--assets-root', type=Path, default=Path.cwd())
        command.add_argument('--config', type=Path)
        command.add_argument('--json', action='store_true', help='Print the versioned JSON response')
        command.add_argument('--operation-id', type=UUID, help='Reuse an exact request ID after a timeout')
        command.add_argument('--expected-version', type=int)
        command.add_argument('--no-start', action='store_true', help='Connect only to an existing conductor')
        if name in {'init', 'build'}:
            command.add_argument('repository', type=Path)
            command.add_argument('--objective', required=True)
            command.add_argument('--profile', choices=('python_cli', 'fastapi'), default='python_cli')
            command.add_argument('--create-repo', action='store_true')
            command.add_argument('--enable-supervisor', action='store_true')
        else:
            command.add_argument('project', type=UUID)
        if name in {'plan', 'build'}:
            command.add_argument('--plan-file', type=Path, help='Submit a reviewed structured PlanAction JSON')
        if name == 'inspect':
            command.add_argument('--operation', type=UUID, help='Inspect an operation receipt')
    server = commands.add_parser('conductor', help='Run the owner process in this terminal')
    server.add_argument('--state-root', type=Path, required=True)
    server.add_argument('--assets-root', type=Path, required=True)
    server.add_argument('--config', type=Path)
    server.add_argument('--idle-seconds', type=float, default=300)


def _launch(state_root: Path, args) -> None:
    if os.name != 'nt':
        raise IPCUnavailableError('current-user named pipes require Windows')
    # Only a fixed trusted module is launched. No request argument is shell code.
    command = [sys.executable, '-I', '-m', 'localforge.conductor.server',
               '--state-root', str(state_root), '--assets-root', str(args.assets_root.resolve())]
    if args.config:
        command.extend(('--config', str(args.config.resolve())))
    state_root.mkdir(parents=True, exist_ok=True)
    log_root = state_root / 'conductor-logs'
    log_root.mkdir(exist_ok=True)
    log_path = log_root / f'{uuid4().hex}.log'
    with log_path.open('xb') as log:
        subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log,
            stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW,
            cwd=state_root)


def execute(args) -> int:
    settings = Settings.from_toml(args.config) if args.config else Settings()
    state_root = (args.state_root or Path(settings.state_root)).resolve()
    endpoint = StateRootOwner(state_root).pipe_endpoint
    operation_id = args.operation_id or uuid4()
    if operation_id.version != 4:
        raise ValueError('operation-id must be UUID4')
    arguments = {}
    project_id = None
    if args.command in {'init', 'build'}:
        arguments = {'repository': str(args.repository.resolve()), 'objective': args.objective,
            'profile': args.profile, 'create_repo': args.create_repo,
            'enable_supervisor': args.enable_supervisor}
    else:
        project_id = args.project
        if project_id.version != 4:
            raise ValueError('project must be UUID4')
    if getattr(args, 'plan_file', None):
        if args.plan_file.stat().st_size > 128 * 1024:
            raise ValueError('plan file exceeds 128 KiB')
        from localforge.models.protocol import PlanAction
        plan = PlanAction.model_validate_json(args.plan_file.read_bytes())
        arguments['plan'] = plan.model_dump(mode='json')
    if getattr(args, 'operation', None):
        arguments['operation_id'] = str(args.operation)
    expected_version = args.expected_version

    def send(message):
        try:
            return request(endpoint, message)
        except (IPCUnavailableError, IPCConnectionTimeoutError):
            if args.no_start:
                raise
            _launch(state_root, args)
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                try:
                    return request(endpoint, message, timeout_seconds=0.5)
                except (IPCUnavailableError, IPCConnectionTimeoutError):
                    time.sleep(0.05)
            raise IPCUnavailableError('conductor failed to become ready; inspect conductor-logs')

    # A retry of a mutation must use the ORIGINAL version. Omitting it on a
    # reused operation ID could otherwise change the durable request hash.
    if project_id and args.command in {'plan', 'run', 'resume', 'pause', 'cancel'} and expected_version is None:
        if args.operation_id:
            raise ValueError('retry requires the original --expected-version')
        status = send(ControlRequest(operation_id=uuid4(), command='status', project_id=project_id))
        if status.status == 'failed':
            print(canonical_json_bytes(status).decode())
            return 1
        expected_version = status.project_version
    message = ControlRequest(operation_id=operation_id, command=args.command,
        project_id=project_id, expected_version=expected_version, arguments=arguments)
    try:
        response = send(message)
    except IPCTimeoutError:
        print(json.dumps({'operation_id': str(operation_id), 'project_id': str(project_id) if project_id else None,
            'expected_version': expected_version, 'status': 'unknown',
            'error_type': 'ipc_timeout', 'next_action': 'inspect operation or retry this exact request'}))
        return 2
    if args.json:
        print(canonical_json_bytes(response).decode())
    else:
        print(f'{response.status}: operation {response.operation_id}')
        if response.project_id:
            print(f'project {response.project_id} version {response.project_version}')
        if response.error_type:
            print(response.error_type)
        if response.result.get('summary'):
            print(response.result['summary'])
        if 'artifact' in response.result:
            print(json.dumps(response.result['artifact'], sort_keys=True))
        if args.command in {'inspect', 'failures'}:
            print(json.dumps(response.result, indent=2))
    return 1 if response.status == 'failed' else 0


def dispatch(args, parser) -> int:
    try:
        if args.command == 'conductor':
            from localforge.conductor.server import main
            arguments = ['--state-root', str(args.state_root), '--assets-root', str(args.assets_root),
                         '--idle-seconds', str(args.idle_seconds)]
            if args.config:
                arguments.extend(('--config', str(args.config)))
            return main(arguments)
        return execute(args)
    except (IPCError, LocalForgeError, ValueError, OSError) as exc:
        # Known errors remain concise. Unexpected conductor exceptions are only
        # stable codes in ControlResponse, never copied into operator output.
        parser.error(str(exc))
