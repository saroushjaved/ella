from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from localforge.benchmarks.operations import REQUIRED_TESTS, operational_qualification
from localforge.conductor.recovery_records import (
    SandboxOwnershipRecord,
    write_sandbox_ownership,
)
from localforge.conductor.runtime import (
    QUALIFIED_FASTAPI_RUNTIME_HASH,
    QUALIFIED_RUNNER_HASH,
    QUALIFIED_RUNTIME_HASH,
)


def synthetic_evidence(root):
    """Synthetic unit data only: never run or accepted as a live qualification."""
    root.mkdir()
    xml = '<testsuite>' + ''.join(f'<testcase name="{name}" />' for name in REQUIRED_TESTS) + '</testsuite>'
    (root / 'regression.xml').write_text(xml)
    record = {'schema_version': 1, 'execution': 'native', 'executor_sha256': 'a' * 64,
        'settings_sha256': 'b' * 64, 'runner_sha256': QUALIFIED_RUNNER_HASH,
        'regression_xml': 'regression.xml', 'native': [], 'artifact_sha256': {}}
    for index, image in enumerate((QUALIFIED_RUNTIME_HASH, QUALIFIED_FASTAPI_RUNTIME_HASH)):
        for case in ('cancellation', 'recovery'):
            run_id = uuid4()
            run_root = root / f'n{index}{case[0]}' / 'sandbox-runs' / str(run_id)
            run_root.mkdir(parents=True)
            now = datetime.now(UTC)
            write_sandbox_ownership(run_root, SandboxOwnershipRecord(run_id=run_id,
                session_id=uuid4(), attempt_id=uuid4(), request_hash='c' * 64,
                state='stopped', created_at=now, stopped_at=now))
            operations = ['list', 'start', 'list'] + (['exec'] if case == 'cancellation' else []) + ['stop', 'list']
            (run_root / 'cli.ndjson').write_text(''.join(json.dumps({'operation': operation,
                'exit_code': 0, 'stdout': json.dumps({'WindowsSandboxEnvironments': []})}) + '\n'
                for operation in operations))
            item = {'case': case, 'environment_sha256': image,
                'cli': (run_root / 'cli.ndjson').relative_to(root).as_posix(),
                'ownership': (run_root / 'ownership.json').relative_to(root).as_posix(),
                'observed_exception': 'SandboxCancelledError', 'first_owner_token': str(uuid4()),
                'second_owner_token': str(uuid4()), 'idempotent_repeat': True}
            record['native'].append(item)
    names = ['regression.xml'] + [item[key] for item in record['native'] for key in ('cli', 'ownership')]
    record['artifact_sha256'] = {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in names}
    return record


@pytest.mark.parametrize('fault', [None, 'source', 'settings', 'simulated', 'missing_image', 'failed_test',
                                'missing_test', 'tampered_log', 'not_cancelled', 'same_owner', 'path_escape'])
def test_operational_gate_revalidates_source_coverage_and_raw_artifacts(tmp_path, fault):
    root = tmp_path / 'q'
    record = synthetic_evidence(root)
    if fault in {'source', 'settings'}:
        record['executor_sha256' if fault == 'source' else 'settings_sha256'] = 'd' * 64
    elif fault == 'simulated':
        record['execution'] = 'simulated'
    elif fault == 'missing_image':
        record['native'].pop()
    elif fault in {'failed_test', 'missing_test'}:
        xml = '<testsuite><testcase name="absent"><failure /></testcase></testsuite>' if fault == 'failed_test' else '<testsuite />'
        (root / 'regression.xml').write_text(xml)
        record['artifact_sha256']['regression.xml'] = hashlib.sha256(xml.encode()).hexdigest()
    elif fault == 'tampered_log':
        (root / record['native'][0]['cli']).write_text('changed')
    elif fault == 'not_cancelled':
        record['native'][0]['observed_exception'] = 'SandboxUnavailableError'
    elif fault == 'same_owner':
        record['native'][1]['second_owner_token'] = record['native'][1]['first_owner_token']
    elif fault == 'path_escape':
        record['regression_xml'] = '../outside.xml'
    path = root / 'qualification.json'
    path.write_text(json.dumps(record))
    result = operational_qualification(path, executor_sha256='a' * 64, settings_sha256='b' * 64)
    assert result['passed'] is (fault is None)
