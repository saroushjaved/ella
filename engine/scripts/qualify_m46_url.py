"""Fresh, bounded URL diagnostic after the long-root startup block; no promotion."""
import asyncio
import hashlib
import json
from pathlib import Path

from qualify_m39_candidate import CompletionBudget, QualificationFactory
from localforge.benchmarks.harness import BenchmarkHarness, Configuration, LiveExecutor, implementation_hash, matrix
from localforge.benchmarks.operations import operational_qualification
from localforge.config import Settings
from localforge.models.profiles import CANDIDATE_MODEL

ROOT = Path(__file__).resolve().parents[1]
SOURCE = 'fc1e3d62c727e2d375abacdbc9ed530db7be8aad3d3cc192660ddab349cda851'


async def main():
    assert implementation_hash() == SOURCE
    root = ROOT / 'build/m46url1'
    root.mkdir(exist_ok=False)
    settings = Settings.from_toml(ROOT / 'docs/linux-executor-9b-qualification.toml')
    assert not settings.supervisor.automatic and settings.supervisor.max_calls_per_project == 0
    executor = LiveExecutor(assets_root=ROOT, settings=settings, allow_supervisor=False, timeout_seconds=7200)
    evidence = ROOT / 'build/m46op-20261104-approved/qualification.json'
    assert operational_qualification(evidence, executor_sha256=SOURCE,
        settings_sha256=executor.settings_sha256, execution_backend='linux_docker')['passed']
    identity = dict(profile_sha256=CANDIDATE_MODEL.fingerprint, implementation_sha256=SOURCE,
        settings_sha256=executor.settings_sha256, authorization='user-20261104-fresh-qualification-and-live-testing',
        qualification_only=True, cloud_calls_authorized=False, local_completions_per_project=512,
        trial_timeout_seconds=7200, operational_qualification=str(evidence.relative_to(ROOT)),
        operational_qualification_sha256=hashlib.sha256(evidence.read_bytes()).hexdigest(),
        qualification_runner_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        diagnostic_only=True, prior_blocked_root='build/m46candidate-20261104-approved')
    with (root / 'candidate-identity.json').open('x', encoding='utf-8') as output:
        json.dump(identity, output, indent=2)
    budget_root = root / 'qualification-budgets'
    budget_root.mkdir()
    budget = CompletionBudget(budget_root, identity)
    executor.shared = QualificationFactory(ROOT, settings=settings, execution_backend='linux_docker', budget=budget)
    harness = BenchmarkHarness(root=root, executor=executor, execution='live', operations_evidence=evidence)
    configuration = Configuration(workers=1, reviewer=True, supervisor=False)
    trial = ('url_shortener', configuration, 1)
    budget.activate('url_shortener/w1-s1-r1-a0/r001')
    print(json.dumps(dict(starting='url_shortener/w1-s1-r1-a0/r001', timeout_seconds=7200)), flush=True)
    try:
        records = await harness.run([trial], max_trials=1)
        summary = harness.summary(matrix())
        (root / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
        print(json.dumps(dict(finished=True, status=records[0].status,
            accepted=bool(records[0].result and records[0].result.acceptance_success),
            local_calls=budget.count, release_gate_passed=False)), flush=True)
    finally:
        await executor.close()
    assert implementation_hash() == SOURCE


if __name__ == '__main__':
    asyncio.run(main())
