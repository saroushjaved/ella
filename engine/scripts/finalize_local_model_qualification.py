"""Publish model qualification only after all nine real, fully measured trials.

Validation runs in a private staging tree before the production gate is written.
This script performs no inference, execution of generated code or cloud calls.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path

from localforge.benchmarks.harness import TrialRecord, implementation_hash
from localforge.conductor.runtime import QUALIFIED_LLAMA_HASH
from localforge.models.profiles import CANDIDATE_MODEL, require_model_qualification
from localforge.observability.reports import ProjectReport
from localforge.security import read_verified_regular_file
from localforge.security.paths import validate_relative_path


def publish_exclusive(staged: Path, destination: Path) -> None:
    """Publish without replacement, then remove the private staging alias."""
    os.link(staged, destination)
    # The production secure reader requires a single link, including on Windows.
    staged.unlink()


def finalize(root: Path, assets: Path) -> Path:
    assets, root = assets.resolve(), root.resolve()
    if not root.is_relative_to(assets / 'build'):
        raise ValueError('qualification_root_outside_build')

    def read(path, *, expected=None, maximum=8 * 1024 * 1024):
        return read_verified_regular_file(path, trusted_root=assets,
            max_bytes=maximum, expected_sha256=expected)[0]

    identity = json.loads(read(root / 'candidate-identity.json', maximum=8192))
    profile = CANDIDATE_MODEL
    if (identity['profile_sha256'] != profile.fingerprint
        or identity['implementation_sha256'] != implementation_hash()
        or identity['cloud_calls_authorized'] is not False
        or identity['local_completions_per_project'] != 512):
        raise ValueError('qualification_cohort_identity_changed')
    read(assets / 'scripts/qualify_m39_repetitions.py', expected=identity['qualification_runner_sha256'])
    artifacts = {}

    def bind(path, expected=None):
        raw = read(path, expected=expected)
        name = path.relative_to(assets).as_posix()
        artifacts[name] = hashlib.sha256(raw).hexdigest()
        return raw

    trials = []
    for name in ('expense_cli', 'url_shortener', 'job_service'):
        for repetition in range(1, 4):
            path = root / name / 'w1-s1-r1-a0' / f'r{repetition:03d}' / 'record.json'
            if not path.exists():
                raise ValueError('qualification_trials_incomplete')
            trial = TrialRecord.model_validate_json(bind(path))
            result = trial.result
            if (trial.benchmark_id != name or trial.repetition != repetition
                or trial.status != 'complete' or result is None or not result.acceptance_success
                or result.unavailable_measurements or result.supervisor_calls != 0
                or result.frontier_assisted != 0 or result.human_rescued != 0
                or result.locally_completed != result.canonical_count):
                raise ValueError('qualification_requires_nine_clean_accepted_trials')
            report_path = path.parent / 'state' / validate_relative_path(result.report_path)
            report = ProjectReport.model_validate_json(bind(report_path, result.report_sha256))
            if (report.project_id != result.project_id or report.project_status.value != 'succeeded'
                or report.autonomy.canonical_completed_locally != result.canonical_count
                or report.supervisor_usage.recorded_calls != 0):
                raise ValueError('qualification_report_disagrees_with_trial')
            trials.append(path.relative_to(assets).as_posix())
    operation = assets / validate_relative_path(identity['operational_qualification'])
    op = json.loads(bind(operation, identity['operational_qualification_sha256']))
    for name, digest in op['artifact_sha256'].items():
        bind(operation.parent / validate_relative_path(name), digest)
    read(assets / 'build/m8-llama-build/bin/llama-server.exe',
        expected=QUALIFIED_LLAMA_HASH, maximum=128 * 1024 * 1024)
    document = {'profile_sha256': profile.fingerprint, 'binary_sha256': QUALIFIED_LLAMA_HASH,
        'implementation_sha256': identity['implementation_sha256'],
        'settings_sha256': identity['settings_sha256'], 'trial_records': trials,
        'operational_qualification': operation.relative_to(assets).as_posix(),
        'artifact_sha256': artifacts}
    encoded = (json.dumps(document, indent=2) + '\n').encode()
    relative = Path('build/model-qualifications') / (profile.sha256 + '.json')
    # The existing production validator checks canonical fixtures, repetitions,
    # source/settings, resource margin and raw native evidence before publication.
    with tempfile.TemporaryDirectory(prefix='qualification-stage-', dir=assets / 'build') as temporary:
        stage = Path(temporary).resolve()
        assert stage.is_relative_to(assets / 'build') and stage != assets / 'build'
        for name, digest in artifacts.items():
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(read(assets / name, expected=digest))
        staged_manifest = stage / relative
        staged_manifest.parent.mkdir(parents=True, exist_ok=True)
        staged_manifest.write_bytes(encoded)
        require_model_qualification(stage, profile, QUALIFIED_LLAMA_HASH)
        for name, digest in artifacts.items():
            read(assets / name, expected=digest)
        destination = assets / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            publish_exclusive(staged_manifest, destination)
        except FileExistsError:
            if read(destination) != encoded:
                raise ValueError('different_model_qualification_already_exists') from None
        require_model_qualification(assets, profile, QUALIFIED_LLAMA_HASH)
    return destination


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    args = parser.parse_args()
    print(finalize(args.root, Path(__file__).resolve().parents[1]))
