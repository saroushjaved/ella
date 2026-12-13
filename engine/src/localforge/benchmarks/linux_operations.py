"""Independently validate raw Linux operational evidence for benchmark gates."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from uuid import UUID
from xml.etree import ElementTree

from localforge.conductor.recovery_records import SandboxOwnershipRecord, read_record
from localforge.domain.execution import VerificationResult, VerificationStatus
from localforge.linux_executor.contracts import LinuxIdentity
from localforge.linux_executor.manager import validate_request
from localforge.linux_executor.policy import container_names, ownership_labels
from localforge.profiles import build_python_profile
from localforge.repository.exchange import SnapshotEntry
from localforge.sandbox.protocol import (
    SandboxRequest,
    SandboxResult,
    parse_mailbox_json,
    validate_sandbox_result,
)
from localforge.security import read_verified_regular_file
from localforge.serialization import canonical_json_bytes
from localforge.tools.workspace import source_tree_hash


def validate_linux_operations(record, *, root, executor_sha256, settings_sha256):
    from localforge.benchmarks.catalog import load_project
    from localforge.benchmarks.operations import REQUIRED_TESTS
    from localforge.benchmarks.preflight import fixed_probe_source

    if (record['schema_version'] != 2 or record['execution'] != 'linux_docker'
        or record['executor_sha256'] != executor_sha256 or record['settings_sha256'] != settings_sha256):
        raise ValueError('linux_operational_identity_mismatch')

    def artifact(name):
        relative = Path(name)
        if relative.is_absolute() or '..' in relative.parts or ':' in name:
            raise ValueError('linux_operational_artifact_path_invalid')
        data, _, _ = read_verified_regular_file(root / relative, trusted_root=root,
            max_bytes=8 * 1024**2, expected_sha256=record['artifact_sha256'][name])
        return data

    identity = LinuxIdentity.model_validate_json(artifact(record['identity']))
    encoded = canonical_json_bytes(identity)
    identity_hash = hashlib.sha256(encoded).hexdigest()
    if identity_hash != record['identity_sha256']:
        raise ValueError('linux_operational_vm_identity_mismatch')
    qualification = json.loads(artifact('execution/qualification.json'))
    required = {'smoke', 'isolation', 'network', 'resources', 'output', 'tamper', 'cancellation', 'recovery'}
    if (qualification['implementation_sha256'] != executor_sha256
        or qualification['identity_sha256'] != identity_hash or qualification['live'] is not True
        or qualification['backend'] != identity.backend or set(qualification['checks']) != required
        or any(value is not True for value in qualification['checks'].values())
        or not qualification['artifact_sha256']):
        raise ValueError('linux_execution_qualification_invalid')
    for name, digest in qualification['artifact_sha256'].items():
        bound_name = 'execution/' + name
        if record['artifact_sha256'][bound_name] != digest:
            raise ValueError('linux_execution_artifact_binding_mismatch')
        artifact(bound_name)
    tests = ElementTree.fromstring(artifact(record['regression_xml'])).findall('.//testcase')
    names = {case.attrib['name'].split('[')[0] for case in tests}
    if (not set(REQUIRED_TESTS).issubset(names)
        or any(case.find(tag) is not None for case in tests for tag in ('failure', 'error', 'skipped'))):
        raise ValueError('linux_operational_regression_incomplete')

    def request_and_owner(item):
        request = SandboxRequest.model_validate_json(artifact(item['request']))
        validate_request(request, identity)
        artifact(item['ownership'])
        owner_path = root / item['ownership']
        owner = read_record(owner_path, 'sandbox_ownership', SandboxOwnershipRecord,
            state_root=owner_path.parent.parent.parent)
        if (owner.state != 'stopped' or owner.stopped_at is None or owner.run_id != request.run_id
            or owner.session_id != request.session_id or owner.attempt_id != request.attempt_id
            or owner.request_hash != request.request_hash):
            raise ValueError('linux_operational_cleanup_unproven')
        return request, owner

    prerequisites = record['prerequisites']
    if len(prerequisites) != 3 or {item['benchmark'] for item in prerequisites} != {'expense_cli', 'url_shortener', 'job_service'}:
        raise ValueError('linux_prerequisite_coverage_missing')
    environment = None
    for item in prerequisites:
        evidence = json.loads(artifact(item['result']))
        request, _ = request_and_owner(item)
        code = fixed_probe_source(load_project(item['benchmark']).required_imports)
        expected_entry = SnapshotEntry(path='test_runtime.py', sha256=hashlib.sha256(code).hexdigest(),
            byte_length=len(code))
        policy = build_python_profile()
        if (request.source_entries != (expected_entry,) or request.policy_hash != policy.policy_hash
            or request.checks != tuple(policy.get_check(name) for name in ('compileall', 'pytest', 'ruff'))):
            raise ValueError('linux_prerequisite_fixture_or_commands_changed')
        environment = source_tree_hash(request.environment_entries)
        verification = VerificationResult.model_validate_json(json.dumps(evidence['verification']))
        raw = parse_mailbox_json(artifact(item['mailbox']), SandboxResult)
        validate_sandbox_result(request, raw, observed_at=datetime.fromisoformat(evidence['finished_at']))
        metrics = json.loads(artifact(item['metrics']))
        if (metrics.get('run_id') != str(request.run_id) or metrics.get('request_hash') != request.request_hash
            or metrics.get('vm_id') != str(identity.vm_id) or type(metrics.get('cold_start_ms')) is not int
            or not 0 <= metrics['cold_start_ms'] <= request.limits.wall_time_seconds * 1000):
            raise ValueError('linux_prerequisite_startup_measurement_invalid')
        if (evidence['status'] != 'passed' or evidence['execution_backend'] != 'linux_docker'
            or evidence['executor_sha256'] != executor_sha256 or evidence['settings_sha256'] != settings_sha256
            or evidence['runner_sha256'] != identity.manager_sha256 or evidence['environment_sha256'] != environment
            or evidence['model_started'] is not False or verification.status is not VerificationStatus.PASS
            or verification.run_id != request.run_id or verification.attempt_id != request.attempt_id
            or verification.source_tree_sha != request.tree_sha or verification.policy_hash != request.policy_hash
            or verification.environment_image_hash != environment
            or tuple(command.command_id for command in request.checks) != ('compileall', 'pytest', 'ruff')
            or tuple(command.command_id for command in verification.commands) != tuple(command.command_id for command in raw.commands)
            or any(command.status.value != 'pass' for command in raw.commands)
            or any(command.status is not VerificationStatus.PASS for command in verification.commands)):
            raise ValueError('linux_prerequisite_failed')
    lifecycle = record['lifecycle']
    if len(lifecycle) != 2 or {item['case'] for item in lifecycle} != {'cancellation', 'recovery'}:
        raise ValueError('linux_lifecycle_coverage_missing')
    for item in lifecycle:
        observation = json.loads(artifact(item['observation']))
        request, owner = request_and_owner(item)
        rows = observation['running']
        if (len(rows) != 1 or rows[0]['State'] != 'running' or rows[0]['Networks'] != 'none'
            or rows[0]['Names'] != container_names(request)[0] or rows[0]['Image'] != identity.image_id
            or observation['remaining_containers'] != []
            or observation['ownership']['document'] != owner.model_dump(mode='json')
            or request.environment_hash != environment):
            raise ValueError('linux_live_lifecycle_not_observed')
        labels = dict(value.split('=', 1) for value in rows[0]['Labels'].split(','))
        if any(labels.get(key) != value for key, value in ownership_labels(request, identity).items()):
            raise ValueError('linux_lifecycle_ownership_mismatch')
        first_owner = UUID(observation['first_owner_token'])
        if first_owner.version != 4:
            raise ValueError('linux_owner_token_invalid')
        if item['case'] == 'cancellation':
            if observation['observed_exception'] != 'SandboxCancelledError':
                raise ValueError('linux_cancellation_not_observed')
        elif (UUID(observation['second_owner_token']).version != 4
              or observation['first_owner_token'] == observation['second_owner_token']
              or observation['idempotent_repeat'] is not True):
            raise ValueError('linux_recovery_not_observed')
