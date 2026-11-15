"""Incomplete and interrupted evidence can never publish model promotion."""
import importlib.util
import json
from pathlib import Path

import pytest

from localforge.models.profiles import CANDIDATE_MODEL
from scripts import finalize_local_model_qualification as finalizer


def test_missing_trials_fail_before_creating_promotion_directory(tmp_path, monkeypatch):
    root = tmp_path / 'build/candidate'
    root.mkdir(parents=True)
    (root / 'candidate-identity.json').write_text(json.dumps({
        'profile_sha256': CANDIDATE_MODEL.fingerprint,
        'implementation_sha256': 'a' * 64, 'cloud_calls_authorized': False,
        'local_completions_per_project': 512,
        'qualification_runner_sha256': 'b' * 64,
    }))
    monkeypatch.setattr(finalizer, 'implementation_hash', lambda: 'a' * 64)
    original = finalizer.read_verified_regular_file

    def read(path, **kwargs):
        if path == tmp_path / 'scripts/qualify_m39_repetitions.py':
            return b'guard-test-only', None, 'b' * 64
        return original(path, **kwargs)

    monkeypatch.setattr(finalizer, 'read_verified_regular_file', read)
    with pytest.raises((OSError, ValueError)):
        finalizer.finalize(root, tmp_path)
    assert not (tmp_path / 'build/model-qualifications').exists()
    assert not list((tmp_path / 'build').glob('qualification-stage-*'))


def test_root_outside_owned_build_is_rejected_without_writes(tmp_path):
    with pytest.raises(ValueError, match='outside_build'):
        finalizer.finalize(tmp_path / 'outside', tmp_path)
    assert not (tmp_path / 'build').exists()


def test_local_comparison_selection_never_schedules_cloud(monkeypatch):
    scripts = Path(__file__).resolve().parents[2] / 'scripts'
    monkeypatch.syspath_prepend(str(scripts))
    spec = importlib.util.spec_from_file_location('local_comparison_guard',
        scripts / 'continue_qualified_local_comparisons.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    selections = module.local_selections()
    assert len(selections) == 36
    assert all(not configuration.supervisor and configuration.slots == 1
        for _, configuration, _ in selections)
    assert {configuration.workers for _, configuration, _ in selections} == {1, 2}
    assert {configuration.reviewer for _, configuration, _ in selections} == {True, False}


def test_publication_is_secure_reader_compatible_and_never_replaces_evidence(tmp_path):
    staged = tmp_path / 'staged.json'
    destination = tmp_path / 'published.json'
    staged.write_bytes(b'validated guard-test data')
    finalizer.publish_exclusive(staged, destination)
    raw, _, _ = finalizer.read_verified_regular_file(destination, trusted_root=tmp_path, max_bytes=100)
    assert raw == b'validated guard-test data'
    assert not staged.exists()
    staged.write_bytes(b'other evidence')
    with pytest.raises(FileExistsError):
        finalizer.publish_exclusive(staged, destination)
    assert destination.read_bytes() == raw
    assert staged.read_bytes() == b'other evidence'
