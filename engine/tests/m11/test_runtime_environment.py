"""Qualified image choice is trusted, durable and bound to verification."""

from __future__ import annotations

import asyncio
import hashlib
import json
import shutil
from uuid import uuid4

import pytest

from localforge.benchmarks.catalog import load_project
from localforge.benchmarks.harness import (
    Configuration,
    LiveExecutor,
    PrerequisiteBlocked,
)
from localforge.conductor import runtime as runtime_module
from localforge.conductor.control import ControlError
from localforge.conductor.ipc import ControlRequest
from localforge.conductor.runtime import LocalRuntimeFactory, ProjectRuntime
from localforge.domain.project import ProjectProfile
from localforge.repository.exchange import SnapshotEntry
from localforge.repository.manager import RepositoryManager
from localforge.tools.workspace import source_tree_hash
from tests.m10.test_runtime import _trial

pytest_plugins = ('tests.m10.test_runtime',)


def fastapi_assets(state, monkeypatch):
    root = state.assets / 'build/m11-runtime-fastapi'
    shutil.copytree(state.assets / 'build/m6-runtime', root)
    for name in ('fastapi', 'httpx', 'pydantic'):
        module = root / 'python/Lib/site-packages' / name / '__init__.py'
        module.parent.mkdir(parents=True)
        module.write_bytes(b'fake offline dependency, never executed')
    entries = tuple(SnapshotEntry(path=path.relative_to(root).as_posix(),
        byte_length=path.stat().st_size, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        for path in sorted(root.rglob('*')) if path.is_file())
    digest = source_tree_hash(entries)
    (state.assets / 'build/m11-runtime-fastapi-manifest.json').write_text(json.dumps({
        'entries': [item.model_dump(mode='json') for item in entries], 'runtime_hash': digest,
    }), encoding='utf-8')
    monkeypatch.setattr(runtime_module, 'QUALIFIED_FASTAPI_RUNTIME_HASH', digest, raising=False)
    return digest


def select_fastapi(state, digest):
    identity = uuid4()
    project = state.project.model_copy(update={'id': identity, 'profile': ProjectProfile.FASTAPI,
        'integration_ref': f'refs/localforge/{identity.hex}/integration',
        'policy_snapshot': {**state.project.policy_snapshot, 'sandbox_runtime_hash': digest},
        'version': 0})
    manager = RepositoryManager(state.repository, state.owner.state_root / 'projects' / identity.hex)
    manager.admit(create_repo=False, integration_ref=project.integration_ref)
    # Policy/profile are immutable after creation: construct a fresh project,
    # never mutate the legacy fixture's persisted selection.
    state.store.create_project(project)
    task = state.task.model_copy(update={'id': uuid4(), 'project_id': identity})
    state.store.create_task(task)
    attempt = state.attempt.model_copy(update={'id': uuid4(), 'task_id': task.id})
    state.store.create_attempt(attempt)
    state.project = project
    state.task, state.attempt = task, attempt


def test_new_project_records_operator_selected_image_before_execution(project_state, monkeypatch):
    digest = fastapi_assets(project_state, monkeypatch)
    shared = LocalRuntimeFactory(project_state.assets, enable_fastapi_runtime=True)
    project_state.control.runtime_factory = shared
    request = ControlRequest(operation_id=uuid4(), command='init', arguments={
        'repository': str(project_state.repository), 'objective': 'Frozen API benchmark',
        'profile': 'fastapi', 'create_repo': False, 'enable_supervisor': False,
    })
    response = asyncio.run(project_state.control.handle(request))
    assert response.status == 'completed'
    project = project_state.store.get_project(response.project_id)
    assert project.policy_snapshot['sandbox_runtime_hash'] == digest
    assert shared.server is None


def test_opt_in_does_not_migrate_existing_unpinned_fastapi_projects(project_state, monkeypatch):
    fastapi_assets(project_state, monkeypatch)
    legacy = project_state.project.model_copy(update={'profile': ProjectProfile.FASTAPI})
    shared = LocalRuntimeFactory(project_state.assets, enable_fastapi_runtime=True)
    runtime = ProjectRuntime(legacy, project_state.control, shared)
    assert runtime.environment_hash == runtime_module.QUALIFIED_RUNTIME_HASH
    assert runtime.verifier.wrapped.runtime_root == project_state.assets / 'build/m6-runtime'


def test_selected_image_cannot_be_resumed_without_operator_opt_in(project_state, monkeypatch):
    digest = fastapi_assets(project_state, monkeypatch)
    select_fastapi(project_state, digest)
    with pytest.raises(ControlError, match='sandbox_environment_selection_invalid'):
        ProjectRuntime(project_state.project, project_state.control, LocalRuntimeFactory(project_state.assets))


def test_tampered_selected_manifest_fails_before_inference(project_state, monkeypatch):
    digest = fastapi_assets(project_state, monkeypatch)
    select_fastapi(project_state, digest)
    path = project_state.assets / 'build/m11-runtime-fastapi-manifest.json'
    document = json.loads(path.read_text())
    document['runtime_hash'] = 'a' * 64
    path.write_text(json.dumps(document))
    with pytest.raises(ControlError, match='sandbox_runtime_unqualified'):
        ProjectRuntime(project_state.project, project_state.control,
            LocalRuntimeFactory(project_state.assets, enable_fastapi_runtime=True))


def test_trial_and_final_verification_bind_the_selected_image(project_state, monkeypatch, fake_guest):
    digest = fastapi_assets(project_state, monkeypatch)
    select_fastapi(project_state, digest)
    runtime = ProjectRuntime(project_state.project, project_state.control,
        LocalRuntimeFactory(project_state.assets, enable_fastapi_runtime=True))
    runtime.manager.admit(create_repo=False, integration_ref=project_state.project.integration_ref,
        expected_initial_sha=project_state.project.initial_sha,
        expected_integration_tip=project_state.project.integration_tip)
    trial = _trial(project_state)
    attestation = asyncio.run(asyncio.to_thread(runtime.trial_verify, trial))
    assert attestation.environment_hash == digest
    assert asyncio.run(runtime.final_verify(project_state.project)) is True
    assert len(fake_guest.requests) == 2
    assert all(request.environment_hash == digest for request in fake_guest.requests)


def test_benchmark_preflight_uses_only_operator_selected_image_and_pins_choice(project_state, monkeypatch):
    fastapi_assets(project_state, monkeypatch)
    enabled = LiveExecutor(assets_root=project_state.assets, enable_fastapi_runtime=True)
    default = LiveExecutor(assets_root=project_state.assets)
    configuration = Configuration(workers=1, reviewer=False, supervisor=False)
    with pytest.raises(PrerequisiteBlocked, match='offline_benchmark_environment_missing'):
        default.preflight(load_project('url_shortener'), configuration)
    enabled.preflight(load_project('url_shortener'), configuration)
    assert default.settings_sha256 != enabled.settings_sha256


@pytest.mark.parametrize('profile,pin', [('python_cli', 'qualified-fastapi'), ('fastapi', 'unknown')])
def test_hash_cannot_select_an_unknown_or_wrong_profile_image(project_state, monkeypatch, profile, pin):
    digest = fastapi_assets(project_state, monkeypatch)
    shared = LocalRuntimeFactory(project_state.assets, enable_fastapi_runtime=True)
    with pytest.raises(ControlError, match='sandbox_environment_selection_invalid'):
        shared.environment_paths(profile, digest if pin == 'qualified-fastapi' else 'a' * 64)
