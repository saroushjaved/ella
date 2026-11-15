"""Complete remaining local matrix cells after genuine model qualification.

Reuse immutable completed trials and the original durable 512-call/project cap.
Measured quality failures are comparison outcomes; blocked infrastructure stops.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
from pathlib import Path

from qualify_m39_candidate import CompletionBudget, QualificationFactory

from localforge.benchmarks.harness import BenchmarkHarness, LiveExecutor, matrix
from localforge.benchmarks.operations import operational_qualification
from localforge.conductor.runtime import QUALIFIED_LLAMA_HASH
from localforge.config import Settings
from localforge.models.profiles import CANDIDATE_MODEL, require_model_qualification
from localforge.security import read_verified_regular_file
from localforge.security.paths import validate_relative_path


def local_selections():
    return tuple(selection for selection in matrix() if not selection[1].supervisor)


async def run(root):
    assets = Path(__file__).resolve().parents[1]
    # This gate precedes budget activation, model construction and any trial.
    require_model_qualification(assets, CANDIDATE_MODEL, QUALIFIED_LLAMA_HASH)
    root = root.resolve()
    if not root.is_relative_to(assets / 'build'):
        raise ValueError('comparison_root_outside_build')
    raw, _, _ = read_verified_regular_file(root / 'candidate-identity.json',
        trusted_root=assets, max_bytes=8192)
    identity = json.loads(raw)
    settings = Settings.from_toml(assets / 'docs/linux-executor-9b-qualification.toml')
    if settings.supervisor.automatic or settings.supervisor.max_calls_per_project:
        raise ValueError('local_comparison_requires_cloud_disabled')
    executor = LiveExecutor(assets_root=assets, settings=settings, timeout_seconds=7200)
    if (identity['implementation_sha256'] != executor.executor_sha256
        or identity['settings_sha256'] != executor.settings_sha256
        or identity['profile_sha256'] != CANDIDATE_MODEL.fingerprint
        or identity['cloud_calls_authorized'] is not False
        or identity['local_completions_per_project'] != 512):
        raise ValueError('comparison_cohort_identity_changed')
    evidence = assets / validate_relative_path(identity['operational_qualification'])
    if (hashlib.sha256(evidence.read_bytes()).hexdigest() != identity['operational_qualification_sha256']
        or not operational_qualification(evidence, executor_sha256=executor.executor_sha256,
            settings_sha256=executor.settings_sha256, execution_backend='linux_docker')['passed']):
        raise ValueError('comparison_operational_evidence_changed')
    budget = CompletionBudget(root / 'qualification-budgets', identity)
    executor.shared = QualificationFactory(assets, settings=settings,
        execution_backend='linux_docker', budget=budget)
    harness = BenchmarkHarness(root=root, executor=executor, execution='live',
        operations_evidence=evidence)
    try:
        for name, configuration, repetition in local_selections():
            budget.activate(f'{name}/{configuration.key}/r{repetition:03d}')
            records = await harness.run([(name, configuration, repetition)], max_trials=1)
            summary = harness.summary(matrix())
            summary['cloud_comparisons_authorized'] = False
            (root / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n')
            print(json.dumps({'trial': f'{name}/{configuration.key}/r{repetition:03d}',
                'statuses': [record.status for record in records], 'local_calls': budget.count}), flush=True)
            if any(record.status != 'complete' for record in records):
                break
    finally:
        await executor.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    asyncio.run(run(parser.parse_args().root))
