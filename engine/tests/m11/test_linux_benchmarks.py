"""Model-free Linux benchmark routing and raw-evidence gate regressions."""

from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest

from localforge.benchmarks import preflight
from localforge.benchmarks.catalog import load_project
from localforge.benchmarks.harness import (
    Configuration,
    LiveExecutor,
    PrerequisiteBlocked,
)
from localforge.benchmarks.operations import REQUIRED_TESTS, operational_qualification
from localforge.conductor.recovery_records import (
    SandboxOwnershipRecord,
    write_sandbox_ownership,
)
from localforge.config import SandboxSettings, Settings
from localforge.errors import SandboxUnavailableError
from localforge.linux_executor import contracts
from localforge.linux_executor.policy import container_names, ownership_labels
from localforge.linux_executor.staging import prepare_linux_run
from localforge.repository.exchange import SnapshotEntry, build_snapshot_manifest
from localforge.sandbox.protocol import (
    SandboxCommandResult,
    SandboxCommandStatus,
    build_sandbox_result,
)
from localforge.serialization import canonical_json_bytes
from localforge.verification import Verifier

pytest_plugins = ('tests.m11.test_linux_executor',)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def synthetic_linux_evidence(root, case):
    """Synthetic unit data only; never installed as a live attestation."""
    original, identity, _, snapshot, runner, entries, policy = case
    root.mkdir()
    (root / 'identity.json').write_bytes(canonical_json_bytes(identity))
    (root / 'execution').mkdir()
    (root / 'execution/proof.txt').write_bytes(b'synthetic unit fixture only')
    qualification = {'backend': identity.backend, 'implementation_sha256': 'a' * 64,
        'identity_sha256': sha(canonical_json_bytes(identity)), 'live': True,
        'checks': dict.fromkeys(('smoke', 'isolation', 'network', 'resources', 'output',
                                 'tamper', 'cancellation', 'recovery'), True),
        'artifact_sha256': {'proof.txt': sha((root / 'execution/proof.txt').read_bytes())}}
    (root / 'execution/qualification.json').write_text(json.dumps(qualification))
    (root / 'regression.xml').write_text('<testsuite>' + ''.join(
        f'<testcase name="{name}" />' for name in REQUIRED_TESTS) + '</testsuite>')

    def own(prepared):
        request = prepared.request
        write_sandbox_ownership(prepared.run_root, SandboxOwnershipRecord(run_id=request.run_id,
            session_id=request.session_id, attempt_id=request.attempt_id, request_hash=request.request_hash,
            state='stopped', created_at=request.created_at, stopped_at=datetime.now(UTC)))

    class Passing:
        def __init__(self, prepared): self.prepared = prepared
        async def run(self, request, *, cancel):
            empty = sha(b'')
            now = datetime.now(UTC)
            result = build_sandbox_result(run_id=request.run_id, operation_id=request.operation_id,
                session_id=request.session_id, attempt_id=request.attempt_id, nonce=request.nonce,
                request_hash=request.request_hash, source_hash=request.source_hash,
                policy_hash=request.policy_hash, environment_hash=request.environment_hash,
                started_at=now, finished_at=now, source_unchanged=True, process_tree_stopped=True,
            error_class=None, commands=[SandboxCommandResult(command_id=check.command_id, status=SandboxCommandStatus.PASS,
                    exit_code=0, duration_ms=1, stdout_base64='', stderr_base64='',
                    stdout_sha256=empty, stderr_sha256=empty, stdout_truncated=False, stderr_truncated=False)
                    for check in request.checks])
            (self.prepared.output_root / 'result.json').write_bytes(canonical_json_bytes(result))
            (self.prepared.output_root / 'metrics.json').write_text(json.dumps({'run_id': str(request.run_id),
                'request_hash': request.request_hash, 'vm_id': str(identity.vm_id), 'cold_start_ms': 12}))
            own(self.prepared)
            return result

    prerequisites = []
    for index, name in enumerate(('expense_cli', 'url_shortener', 'job_service')):
        state = root / f'p{index}'
        state.mkdir()
        source = state / 'fixed-source'
        source.mkdir()
        code = preflight.fixed_probe_source(load_project(name).required_imports)
        (source / 'test_runtime.py').write_bytes(code)
        frozen = build_snapshot_manifest(operation_id=uuid4(), project_id=uuid4(), task_id=uuid4(),
            attempt_id=uuid4(), source_revision='1' * 40, root_path=source,
            entries=(SnapshotEntry(path='test_runtime.py', sha256=sha(code), byte_length=len(code)),),
            created_at=datetime.now(UTC))
        verifier = Verifier(state_root=state, runtime_root=original.input_root / 'runtime',
            environment_entries=entries, runner_path=runner, expected_runner_sha256=identity.manager_sha256,
            prepare_run=prepare_linux_run, backend_factory=Passing)
        result = asyncio.run(verifier.verify(snapshot=frozen, session_id=uuid4(), policy=policy,
            command_ids=('compileall', 'pytest', 'ruff'), cancel=SimpleNamespace()))
        run = next((state / 'sandbox-runs').iterdir())
        (state / 'result.json').write_text(json.dumps({'status': 'passed', 'execution_backend': 'linux_docker',
            'executor_sha256': 'a' * 64, 'settings_sha256': 'b' * 64, 'runner_sha256': identity.manager_sha256,
            'environment_sha256': result.environment_image_hash, 'model_started': False,
            'finished_at': datetime.now(UTC).isoformat(), 'verification': result.model_dump(mode='json')}))
        prerequisites.append({'benchmark': name, 'result': f'p{index}/result.json',
            'request': (run / 'input/request.json').relative_to(root).as_posix(),
            'mailbox': (run / 'output/result.json').relative_to(root).as_posix(),
            'metrics': (run / 'output/metrics.json').relative_to(root).as_posix(),
            'ownership': (run / 'ownership.json').relative_to(root).as_posix()})
    lifecycle = []
    for name in ('cancellation', 'recovery'):
        state = root / name
        state.mkdir()
        prepared = prepare_linux_run(state_root=state, snapshot=snapshot, policy=policy,
            command_ids=('pytest',), runtime_root=original.input_root / 'runtime', environment_entries=entries,
            runner_path=runner, expected_runner_sha256=identity.manager_sha256, session_id=uuid4())
        own(prepared)
        observation = {'running': [{'State': 'running', 'Networks': 'none', 'Names': container_names(prepared.request)[0],
            'Image': identity.image_id, 'Labels': ','.join(key + '=' + value for key, value in ownership_labels(prepared.request, identity).items())}],
            'ownership': json.loads((prepared.run_root / 'ownership.json').read_bytes()),
            'remaining_containers': [], 'first_owner_token': str(uuid4()), 'second_owner_token': str(uuid4()),
            'idempotent_repeat': True, 'observed_exception': 'SandboxCancelledError'}
        (state / 'observation.json').write_text(json.dumps(observation))
        lifecycle.append({'case': name, 'observation': name + '/observation.json',
            'request': (prepared.input_root / 'request.json').relative_to(root).as_posix(),
            'ownership': (prepared.run_root / 'ownership.json').relative_to(root).as_posix()})
    return {'schema_version': 2, 'execution': 'linux_docker', 'executor_sha256': 'a' * 64,
        'settings_sha256': 'b' * 64, 'identity': 'identity.json', 'identity_sha256': sha(canonical_json_bytes(identity)),
        'regression_xml': 'regression.xml', 'prerequisites': prerequisites, 'lifecycle': lifecycle,
        'artifact_sha256': {path.relative_to(root).as_posix(): sha(path.read_bytes())
                           for path in root.rglob('*') if path.is_file()}}


@pytest.mark.parametrize('fault', [None, 'source', 'settings', 'windows', 'missing_project', 'failed_probe',
    'mailbox_nonce', 'execution_not_live', 'missing_execution_check', 'execution_hash', 'image',
    'labels', 'running', 'network', 'remaining', 'not_cancelled', 'same_owner', 'not_idempotent',
    'tampered_artifact', 'path_escape', 'failed_regression', 'missing_regression', 'duplicate_project_probe', 'metrics'])
def test_linux_operations_revalidate_raw_evidence(linux_case, tmp_path, fault):
    root = tmp_path / 'q'
    record = synthetic_linux_evidence(root, linux_case)

    def mutate(name, change):
        path = root / name
        value = json.loads(path.read_bytes())
        change(value)
        path.write_text(json.dumps(value))
        record['artifact_sha256'][name] = sha(path.read_bytes())

    if fault in {'source', 'settings'}:
        record['executor_sha256' if fault == 'source' else 'settings_sha256'] = 'c' * 64
    elif fault == 'windows': record['execution'] = 'native'
    elif fault == 'missing_project': record['prerequisites'].pop()
    elif fault == 'duplicate_project_probe':
        record['prerequisites'][1] = {**record['prerequisites'][0], 'benchmark': 'url_shortener'}
    elif fault == 'failed_probe': mutate(record['prerequisites'][0]['result'], lambda d: d.update(status='failed'))
    elif fault == 'mailbox_nonce':
        def forge(d):
            d.pop('result_hash')
            d['nonce'] = '0' * 64
            d.update(build_sandbox_result(**d).model_dump(mode='json'))
        mutate(record['prerequisites'][0]['mailbox'], forge)
    elif fault == 'metrics': mutate(record['prerequisites'][0]['metrics'], lambda d: d.update(request_hash='f' * 64))
    elif fault == 'execution_not_live': mutate('execution/qualification.json', lambda d: d.update(live=False))
    elif fault == 'missing_execution_check': mutate('execution/qualification.json', lambda d: d['checks'].pop('network'))
    elif fault == 'execution_hash': mutate('execution/qualification.json', lambda d: d.update(implementation_sha256='f' * 64))
    elif fault in {'image', 'labels', 'running', 'network', 'remaining', 'not_cancelled', 'same_owner', 'not_idempotent'}:
        index = 1 if fault in {'same_owner', 'not_idempotent'} else 0
        def corrupt(d):
            if fault == 'image': d['running'][0]['Image'] = 'sha256:' + 'f' * 64
            elif fault == 'labels': d['running'][0]['Labels'] = 'io.localforge.request=bad'
            elif fault == 'running': d['running'][0]['State'] = 'exited'
            elif fault == 'network': d['running'][0]['Networks'] = 'bridge'
            elif fault == 'remaining': d['remaining_containers'] = ['still-running']
            elif fault == 'not_cancelled': d['observed_exception'] = 'TimeoutError'
            elif fault == 'same_owner': d['second_owner_token'] = d['first_owner_token']
            else: d['idempotent_repeat'] = False
        mutate(record['lifecycle'][index]['observation'], corrupt)
    elif fault == 'tampered_artifact': (root / 'execution/proof.txt').write_bytes(b'changed')
    elif fault == 'path_escape': record['regression_xml'] = '../outside.xml'
    elif fault in {'failed_regression', 'missing_regression'}:
        path = root / 'regression.xml'
        path.write_text('<testsuite><testcase name="absent"><failure /></testcase></testsuite>' if fault == 'failed_regression' else '<testsuite />')
        record['artifact_sha256']['regression.xml'] = sha(path.read_bytes())
    path = root / 'qualification.json'
    path.write_text(json.dumps(record))
    result = operational_qualification(path, executor_sha256='a' * 64, settings_sha256='b' * 64,
        execution_backend='linux_docker')
    assert result['passed'] is (fault is None)
    assert not operational_qualification(path, executor_sha256='a' * 64, settings_sha256='b' * 64)['passed']


def test_linux_preflight_requires_operations_before_model(tmp_path, monkeypatch):
    executor = LiveExecutor(assets_root=tmp_path, settings=Settings(sandbox=SandboxSettings(backend='linux_docker')))
    monkeypatch.setattr(executor.shared, 'environment_hash_for', lambda _: 'a' * 64)
    calls = []
    def require(*args, **kwargs):
        calls.append(kwargs)
        raise SandboxUnavailableError('missing')
    monkeypatch.setattr(contracts, 'require_benchmark_qualification', require)
    configuration = Configuration(workers=1, reviewer=False, supervisor=False)
    with pytest.raises(PrerequisiteBlocked, match='linux_benchmark_qualification_pending'):
        executor.preflight(load_project('expense_cli'), configuration)
    assert calls == [{'executor_sha256': executor.executor_sha256, 'settings_sha256': executor.settings_sha256}]
    assert executor.shared.server is None
    monkeypatch.setattr(contracts, 'require_benchmark_qualification', lambda *args, **kwargs: None)
    executor.preflight(load_project('expense_cli'), configuration)


@pytest.mark.parametrize('fault', [None, 'digest', 'vm', 'path', 'source', 'settings', 'evidence_changed'])
def test_linux_benchmark_pointer_is_bound_to_owned_assets_and_current_pins(linux_case, tmp_path, fault):
    root = tmp_path / 'build'
    root.mkdir()
    vm = root / 'linux-vm'
    (vm / 'runtime').mkdir(parents=True)
    identity = linux_case[1]
    (vm / 'runtime/identity.json').write_bytes(canonical_json_bytes(identity))
    evidence = root / 'operations'
    record = synthetic_linux_evidence(evidence, linux_case)
    path = evidence / 'qualification.json'
    path.write_text(json.dumps(record))
    pointer = {'path': str(path), 'sha256': sha(path.read_bytes()),
               'identity_sha256': sha(canonical_json_bytes(identity))}
    source, settings = 'a' * 64, 'b' * 64
    if fault == 'digest': pointer['sha256'] = 'f' * 64
    elif fault == 'vm': pointer['identity_sha256'] = 'f' * 64
    elif fault == 'path': pointer['path'] = str(tmp_path / 'outside.json')
    elif fault == 'source': source = 'f' * 64
    elif fault == 'settings': settings = 'f' * 64
    elif fault == 'evidence_changed': path.write_text('{}')
    (vm / 'benchmark-qualification.json').write_text(json.dumps(pointer))
    if fault is None:
        contracts.require_benchmark_qualification(vm, executor_sha256=source, settings_sha256=settings)
    else:
        with pytest.raises(SandboxUnavailableError, match='operational qualification'):
            contracts.require_benchmark_qualification(vm, executor_sha256=source, settings_sha256=settings)


def test_linux_probe_routes_to_linux_verifier_and_qualified_identity(tmp_path, monkeypatch):
    from localforge.linux_executor import verifier
    root = tmp_path / 'probe'
    root.mkdir()
    shared = SimpleNamespace(execution_backend='linux_docker', assets_root=tmp_path,
        environment_hash_for=lambda _: 'a' * 64)
    observed = []
    def create(**kwargs):
        observed.append(kwargs)
        return SimpleNamespace(environment_hash='a' * 64)
    monkeypatch.setattr(verifier, 'LinuxVerifier', create)
    monkeypatch.setattr(preflight, '_fixture', lambda *args, **kwargs: 'fixed-snapshot')
    actual, snapshot, environment = preflight.prepare_probe(shared, load_project('job_service'), root)
    assert snapshot == 'fixed-snapshot' and environment == actual.environment_hash
    assert observed[0]['assets_root'] == tmp_path
    shared.environment_hash_for = lambda _: 'b' * 64
    with pytest.raises(ValueError, match='environment_changed'):
        preflight.prepare_probe(shared, load_project('job_service'), root)
