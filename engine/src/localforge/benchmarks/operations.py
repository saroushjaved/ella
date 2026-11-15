"""Source-bound operational qualification, separate from quality repetitions."""

from __future__ import annotations

import json
from pathlib import Path
from xml.etree import ElementTree

from localforge.conductor.recovery_records import SandboxOwnershipRecord, read_record
from localforge.conductor.runtime import (
    QUALIFIED_FASTAPI_RUNTIME_HASH,
    QUALIFIED_RUNNER_HASH,
    QUALIFIED_RUNTIME_HASH,
)
from localforge.errors import LocalForgeError
from localforge.sandbox.windows import _listed_instances
from localforge.security import read_verified_regular_file

REQUIRED_TESTS = (
    'test_cancel_receipt_stays_accepted_until_previous_publication_drains',
    'test_restart_interrupts_old_session_and_preserves_original_snapshot',
    'test_restart_reconciles_exact_durable_publication',
    'test_only_proven_stale_sandbox_is_stopped',
    'test_sandbox_recovery_checks_request_ownership_identity',
)


def operational_qualification(path: Path | None, *, executor_sha256, settings_sha256,
                              execution_backend='windows_sandbox'):
    """Validate retained raw evidence, not caller-supplied success booleans."""
    if path is None:
        return {'passed': False, 'reason': 'operational_qualification_missing'}
    try:
        root = path.absolute().parent
        data, _, _ = read_verified_regular_file(path, trusted_root=root, max_bytes=64 * 1024)
        record = json.loads(data)
        if execution_backend == 'linux_docker':
            from localforge.benchmarks.linux_operations import validate_linux_operations
            validate_linux_operations(record, root=root, executor_sha256=executor_sha256,
                settings_sha256=settings_sha256)
            return {'passed': True, 'reason': None, 'path': str(path), 'execution_backend': 'linux_docker'}
        if execution_backend != 'windows_sandbox':
            raise ValueError('unknown_operational_backend')
        if (record['schema_version'] != 1 or record['execution'] != 'native'
            or record['executor_sha256'] != executor_sha256 or record['settings_sha256'] != settings_sha256
            or record['runner_sha256'] != QUALIFIED_RUNNER_HASH):
            raise ValueError('operational_qualification_identity_mismatch')

        def artifact(name):
            relative = Path(name)
            if relative.is_absolute() or '..' in relative.parts or ':' in name:
                raise ValueError('operational_artifact_path_invalid')
            content, _, _ = read_verified_regular_file(root / relative, trusted_root=root,
                max_bytes=8 * 1024 * 1024, expected_sha256=record['artifact_sha256'][name])
            return content

        tests = ElementTree.fromstring(artifact(record['regression_xml'])).findall('.//testcase')
        if not tests or any(case.find(tag) is not None for case in tests for tag in ('failure', 'error', 'skipped')):
            raise ValueError('operational_regression_incomplete')
        names = {case.attrib['name'].split('[')[0] for case in tests}
        if not set(REQUIRED_TESTS).issubset(names):
            raise ValueError('operational_regression_coverage_missing')
        native = record['native']
        expected = {(image, case) for image in (QUALIFIED_RUNTIME_HASH, QUALIFIED_FASTAPI_RUNTIME_HASH)
                    for case in ('cancellation', 'recovery')}
        if {(item['environment_sha256'], item['case']) for item in native} != expected or len(native) != 4:
            raise ValueError('native_operational_coverage_missing')
        for item in native:
            # The producer writes these after checking the observed behavior.
            # Revalidate the actual CLI trace and ownership marker on every read.
            cli = [json.loads(line) for line in artifact(item['cli']).splitlines()]
            owner_path = root / item['ownership']
            artifact(item['ownership'])
            owner = read_record(owner_path, 'sandbox_ownership', SandboxOwnershipRecord,
                state_root=owner_path.parent.parent.parent)
            identity = str(owner.run_id)
            if owner.state != 'stopped' or owner.stopped_at is None:
                raise ValueError('native_guest_not_drained')
            operations = [entry['operation'] for entry in cli]
            if 'start' not in operations or 'stop' not in operations or operations[-1] != 'list':
                raise ValueError('native_lifecycle_trace_incomplete')
            if identity in _listed_instances(json.loads(cli[-1]['stdout'])):
                raise ValueError('native_guest_still_live')
            if item['case'] == 'cancellation':
                if item['observed_exception'] != 'SandboxCancelledError' or 'exec' not in operations:
                    raise ValueError('native_cancel_not_observed')
            elif (item['first_owner_token'] == item['second_owner_token']
                  or item['idempotent_repeat'] is not True or operations.count('stop') != 1):
                raise ValueError('native_recovery_not_observed')
        return {'passed': True, 'reason': None, 'path': str(path)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, LocalForgeError, ElementTree.ParseError):
        return {'passed': False, 'reason': 'operational_qualification_invalid'}
