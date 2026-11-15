"""Read-only final Linux identity, qualification, and idle-container audit."""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

from localforge.benchmarks.catalog import load_project
from localforge.benchmarks.harness import Configuration, LiveExecutor
from localforge.conductor.runtime import LocalRuntimeFactory
from localforge.config import Settings
from localforge.domain.project import ProjectProfile
from localforge.linux_executor.contracts import (
    LinuxConnection,
    load_identity,
    require_qualification,
)
from localforge.linux_executor.transport import SSHTransport, ssh_argv


def audit(assets, *, timeout_seconds=7200, config_path=None):
    root = assets / 'build/linux-vm'
    identity = load_identity(root / 'runtime/identity.json')
    require_qualification(root, identity)
    connection = LinuxConnection.model_validate_json((root / 'connection.json').read_bytes())
    health = SSHTransport(connection).call({'action': 'health'})
    if type(identity).model_validate_json(health) != identity:
        raise ValueError('installed identity changed')
    admin = connection.model_copy(update={'identity_file': str(root / 'credentials/admin')})
    command = ('sudo -n -u lfexec env XDG_RUNTIME_DIR=/run/user/1001 '
        'DOCKER_HOST=unix:///run/user/1001/docker.sock /usr/bin/docker container ls '
        '--all --no-trunc --format \'{{json .}}\'')
    inventory = subprocess.run([*ssh_argv(admin)[:-1], 'lfadmin@' + admin.host, command],
        capture_output=True, check=True, timeout=20)
    rows = [json.loads(line) for line in inventory.stdout.splitlines()]
    if rows:
        raise ValueError('dedicated executor is not empty after qualification')
    settings = Settings.from_toml(config_path or assets / 'docs/linux-executor.toml')
    shared = LocalRuntimeFactory(assets, execution_backend=settings.sandbox.backend)
    environment_hash = shared.environment_hash_for(ProjectProfile.PYTHON_CLI)
    executor = LiveExecutor(assets_root=assets, settings=settings, timeout_seconds=timeout_seconds)
    executor.preflight(load_project('expense_cli'), Configuration(workers=1, reviewer=False, supervisor=False))
    if shared.server is not None or executor.shared.server is not None:
        raise ValueError('read-only audit started a model')
    return {'status': 'passed', 'vm_id': str(identity.vm_id),
        'environment_hash': environment_hash, 'remaining_containers': rows,
        'management_health': 'passed', 'production_environment_selection': 'passed',
        'linux_benchmark_gate': 'passed_current_source_settings_and_identity',
        'settings_sha256':executor.settings_sha256, 'model_calls': 0, 'cloud_calls': 0}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--timeout-seconds', type=int, default=7200)
    parser.add_argument('--config',type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(Path(__file__).resolve().parents[1], timeout_seconds=args.timeout_seconds,
        config_path=args.config), indent=2))
