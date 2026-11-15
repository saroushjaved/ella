"""Run bounded local qualification with an explicit, separately pinned deadline.

The original 900-second pilot and its sealed runner stay immutable. A new cohort
starts from blank frozen fixtures and cannot inherit a previous trial's success.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
from pathlib import Path

from qualify_m39_candidate import CompletionBudget, QualificationFactory

from localforge.benchmarks.harness import (
    BenchmarkHarness,
    Configuration,
    LiveExecutor,
    matrix,
)
from localforge.benchmarks.operations import operational_qualification
from localforge.config import Settings
from localforge.models.profiles import CANDIDATE_MODEL
from localforge.security import read_verified_regular_file


async def run(args):
    assets = Path(__file__).resolve().parents[1]
    root = args.root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    settings = Settings.from_toml(assets / 'docs/linux-executor-9b-qualification.toml')
    if settings.supervisor.automatic or settings.supervisor.max_calls_per_project != 0:
        raise ValueError('local_qualification_requires_supervisor_disabled')
    executor = LiveExecutor(assets_root=assets, settings=settings,
        allow_supervisor=False, timeout_seconds=args.timeout_seconds)
    evidence = args.operations_evidence.resolve()
    if not evidence.is_relative_to(assets) or not operational_qualification(evidence,
        executor_sha256=executor.executor_sha256, settings_sha256=executor.settings_sha256,
        execution_backend='linux_docker')['passed']:
        raise ValueError('matching_operational_qualification_required')
    identity = {'profile_sha256': CANDIDATE_MODEL.fingerprint,
        'implementation_sha256': executor.executor_sha256,
        'settings_sha256': executor.settings_sha256,
        'authorization': 'logs/m11-m39-profile-authorization-20261101.json',
        'qualification_only': True, 'cloud_calls_authorized': False,
        'local_completions_per_project': 512,
        'trial_timeout_seconds': args.timeout_seconds,
        'operational_qualification': evidence.relative_to(assets).as_posix(),
        'operational_qualification_sha256': hashlib.sha256(evidence.read_bytes()).hexdigest(),
        'qualification_runner_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    identity_path = root / 'candidate-identity.json'
    if identity_path.exists():
        raw, _, _ = read_verified_regular_file(identity_path, trusted_root=root, max_bytes=8192)
        if json.loads(raw) != identity:
            raise ValueError('candidate_qualification_identity_changed')
    else:
        with identity_path.open('x', encoding='utf-8') as output:
            json.dump(identity, output, indent=2)
    budget_root = root / 'qualification-budgets'
    budget_root.mkdir(exist_ok=True)
    budget = CompletionBudget(budget_root, identity)
    executor.shared = QualificationFactory(assets, settings=settings,
        execution_backend='linux_docker', budget=budget)
    harness = BenchmarkHarness(root=root, executor=executor, execution='live',
        operations_evidence=evidence)
    configuration = Configuration(workers=1, reviewer=True, supervisor=False)
    # Always require a genuinely accepted initial expense trial in this cohort.
    # Completed trials are skipped by the ordinary immutable journal on resume.
    selections = [('expense_cli', configuration, 1)]
    if not args.initial_only:
        # Exercise all three project sizes before spending time on repeats.
        selections += [(name, configuration, rep) for rep in range(1, 4)
            for name in ('expense_cli', 'url_shortener', 'job_service')
            if (name, rep) != ('expense_cli', 1)]
    try:
        for selection in selections:
            name, cfg, repetition = selection
            print(json.dumps({'starting': f'{name}/{cfg.key}/r{repetition:03d}',
                'timeout_seconds': args.timeout_seconds}), flush=True)
            budget.activate(f'{name}/{cfg.key}/r{repetition:03d}')
            records = await harness.run([selection], max_trials=1)
            summary = harness.summary(matrix())
            summary['qualification_profile_sha256'] = CANDIDATE_MODEL.fingerprint
            (root / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n')
            accepted = all(record.status == 'complete' and record.result is not None
                and record.result.acceptance_success for record in records)
            print(json.dumps({'trial': f'{name}/{cfg.key}/r{repetition:03d}',
                'accepted': accepted, 'local_calls': budget.count}), flush=True)
            if not accepted:
                break
    finally:
        await executor.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--operations-evidence', type=Path, required=True)
    parser.add_argument('--timeout-seconds', type=int, default=7200, help='Per-trial deadline, 1–7200 seconds')
    parser.add_argument('--initial-only', action='store_true')
    args = parser.parse_args()
    if not 1 <= args.timeout_seconds <= 7200:
        parser.error('timeout-seconds must be between 1 and 7200')
    asyncio.run(run(args))
