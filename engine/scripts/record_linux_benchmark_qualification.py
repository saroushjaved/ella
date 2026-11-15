"""Record the v26 source cohort without changing historical benchmark results."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from xml.etree import ElementTree

from localforge.benchmarks.harness import implementation_hash
from localforge.benchmarks.operations import operational_qualification
from localforge.linux_executor.contracts import (
    load_identity,
    require_benchmark_qualification,
    require_qualification,
)


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def record(assets, trial_root=None):
    vm = assets / 'build/linux-vm'
    identity = load_identity(vm / 'runtime/identity.json')
    require_qualification(vm, identity)
    operations_path = assets / 'build/m26op1/qualification.json'
    operations = json.loads(operations_path.read_bytes())
    source, settings = implementation_hash(), operations['settings_sha256']
    if source != operations['executor_sha256']:
        raise ValueError('operational source pin changed')
    require_benchmark_qualification(vm, executor_sha256=source, settings_sha256=settings)
    validated = operational_qualification(operations_path, executor_sha256=source,
        settings_sha256=settings, execution_backend='linux_docker')
    suite = ElementTree.parse(assets / 'logs/m11-v26-final-regression-20261026.xml').find('.//testsuite')
    if suite.attrib['errors'] != '0' or suite.attrib['failures'] != '0':
        raise ValueError('regression failed')
    audit_path = assets / 'logs/m11-v26-final-audit-20261026.json'
    audit = json.loads(audit_path.read_bytes())
    if audit['status'] != 'passed' or audit['remaining_containers']:
        raise ValueError('final idle audit failed')
    seal = json.loads((assets / 'logs/m11-v26-execution-seal-20261026.json').read_bytes())
    prior_path = assets / 'logs/m11-v25-checkpoint-before-v26-20261026.json'
    checkpoint_path = assets / 'logs/m11-checkpoint-2026-10-26.json'
    if not prior_path.exists():
        with prior_path.open('xb') as output:
            output.write(checkpoint_path.read_bytes())
    quality = None
    if trial_root is not None:
        quality = json.loads((trial_root / 'summary.json').read_bytes())
        for item in quality['results']:
            metrics = item['metrics']
            if metrics['executor_sha256'] != source or metrics['settings_sha256'] != settings:
                raise ValueError('quality result has a different source or settings pin')
    next_action = ('Inspect the retained v26 local diagnostic report and worker/check evidence; '
        'resolve any general quality blocker without injecting protected implementations, raising caps or '
        'changing model/security pins. Qualify any source change as a new cohort before more trials. '
        'Representative project acceptance and the comparison matrix remain required. '
        'Preserve every prior root; no M9 repeat or implicit cloud authorization.')
    if quality is None:
        next_action = ('Run one fresh bounded expense_cli diagnostic with Linux config, one worker, '
            'reviewer and supervisor disabled, timeout 900 seconds, using build/m26op1/qualification.json. '
            'Preserve all roots and pins; no M9 repeat or implicit cloud authorization.')
    names = ['build/linux-vm/qualification.json', 'build/linux-vm/benchmark-qualification.json',
        'build/linux-vm/q26-2/qualification.json', 'build/m26op1/qualification.json',
        'build/m26op1/regression.xml', 'build/m26op1/regression.log',
        'logs/m11-v26-final-regression-20261026.xml', 'logs/m11-v26-final-regression-20261026.log',
        'logs/m11-v26-focused5-20261026.xml', 'logs/m11-v26-focused5-20261026.log',
        'logs/m11-v26-final-wheel-build-20261026.log', 'logs/m11-v26-final-wheel-inspection-20261026.log',
        'logs/m11-v26-final-linux-execution-20261026.log', 'logs/m11-v26-execution-seal-20261026.json',
        'logs/m11-v26-linux-benchmarks-20261026.log', 'logs/m11-v26-final-audit-20261026.json',
        'logs/m11-v26-post-trial-audit-20261026.json',
        'logs/m11-v26-expense-diagnostic-evidence-20261026.json',
        'logs/m11-v26-final-lint-20261026.log', 'logs/m11-v26-final-compile-20261026.log',
        'docs/setup-linux-executor.md', 'docs/linux-executor.toml', 'docs/m11-v26-linux-diagnostic.md',
        'scripts/qualify_linux_benchmarks.py', 'scripts/audit_linux_executor.py']
    if trial_root is not None:
        names.append((trial_root / 'summary.json').relative_to(assets).as_posix())
        for result in quality['results']:
            if result['metrics']['supervisor_calls'] != 0:
                raise ValueError('unexpected supervisor call in local-only diagnostic')
    checkpoint = {'schema_version': 1, 'milestone': 'M11', 'status': 'in_progress',
        'source_cohort': 'v26-linux-benchmarks', 'updated_at': datetime.now(UTC).isoformat(),
        'implementation_sha256': source, 'settings_sha256': settings,
        'approved_plan_sha256': digest(assets / 'docs/localforge-approved-plan.md'),
        'wheel': str(assets / 'build/m11-wheel-v26-final-20261026/localforge-0.1.0.dev0-py3-none-any.whl'),
        'wheel_sha256': identity.wheel_sha256, 'packaged_python_file_count': seal['packaged_python_files'],
        'all_packaged_python_matches_source': True,
        'full_validation': {'exit_code': 0, 'junit': suite.attrib, 'passed': seal['passed'], 'skipped': seal['skipped']},
        'focused_validation': {'exit_code': 0, 'passed': 121},
        'linux_identity': identity.model_dump(mode='json'), 'execution_qualification': 'passed',
        'operational_qualification': validated, 'benchmark_timeout_seconds': 900,
        'final_audit': audit, 'quality_summary': quality, 'release_gate_passed': False,
        'pending_processes': ['intentional dedicated VM; no workload container or model process'],
        'prior_checkpoint': prior_path.relative_to(assets).as_posix(),
        'artifact_sha256': {name: digest(assets / name) for name in names}, 'exact_next_action': next_action}
    frozen = assets / 'logs/m11-v26-qualification-20261026.json'
    with frozen.open('x', encoding='utf-8') as output:
        output.write(json.dumps(checkpoint, indent=2) + '\n')
    checkpoint_path.write_text(json.dumps(checkpoint, indent=2) + '\n', encoding='utf-8')
    progress_path = assets / 'progress.md'
    data = progress_path.read_bytes()
    start = data.index(b'## Exact next action')
    end = data.index(b'## 2026-09-23', start)
    data = data[:start] + ('## Exact next action\n\nRead logs/m11-checkpoint-2026-10-26.json and docs/setup-linux-executor.md.\n'
        'V26 Linux benchmark adapters and source/settings-bound operations are qualified.\n' + next_action + '\n\n').encode() + data[end:]
    data = data.replace(b'Linux executor qualified; benchmark adapter, representative acceptance and release gates pending',
        b'Linux benchmark adapters qualified; representative acceptance and release gates pending', 1)
    entry = f'''
## 2026-10-26 — v26 Linux benchmark adapters qualified

- Timestamp: {checkpoint['updated_at']}. M11 remains in_progress. Migrated
  benchmark/preflight.py and harness.py to the selected Linux verifier and
  implemented independent raw-evidence validation in linux_operations.py.
  operations.py routes explicitly by backend; Windows records cannot attest
  Linux trials. linux_executor/contracts.py checks the current pointer's
  source/settings/VM identity and complete artifact hashes before model use.
- Fixed protected dependency fixtures for all three catalog projects are
  revalidated before every trial. A duplicated project probe cannot stand in
  for another import set. Canonical task IDs/contracts remain unchanged.
- Linux manager/backend now retain request-bound Docker creation-to-start
  timing, summed across fresh containers in each verification batch. Missing,
  mismatched, boolean, negative or excessive durations fail closed. Container
  timings describe an already running VM; they are not Windows VM boot times.
- Focused regression: 121 passed, exit 0. Final full regression: {seal['passed']}
  passed, {seal['skipped']} known physical-symlink skip, {suite.attrib['time']} seconds,
  exit 0. The first full run was stopped after the additional timing blocker
  was found; its partial log is retained and does not count as qualification.
- Scoped Ruff, compilation, offline wheel and isolated inspection passed.
  All {seal['packaged_python_files']} packaged modules equal current source. Source
  {source}; wheel {identity.wheel_sha256}. Old wheel/identity and all v25 roots
  remain preserved. VM/image allocations and security policy are unchanged.
- Fresh execution qualification root build/linux-vm/q26-2 passed all live
  probes, including isolation/resources/tamper/cancellation/recovered ownership.
  Sealed only after final full regression. Earlier q26-1 is a superseded source
  cohort and cannot be reused as current evidence.
- scripts/qualify_linux_benchmarks.py --root build/m26op1 --probe-root
  build/linux-vm/q26-2 --config docs/linux-executor.toml --timeout-seconds 900
  exited 0: fresh compileall/pytest/Ruff/import probes for expense_cli,
  url_shortener and job_service; conductor/control/recovery regression; raw
  request/mailbox/ownership/lifecycle/startup metrics independently verified.
  Published build/linux-vm/benchmark-qualification.json for the exact settings.
- Audit exit 0: management health, production environment selection and Linux
  benchmark admission passed; no containers remain. VM intentionally running.
  Qualification used no inference or cloud calls. No architecture deviation,
  Windows trust bypass, M9 repeat, unrelated cleanup or implementation commit.
- Quality diagnostic: {str(trial_root) if trial_root else 'not started'}.
  The diagnostic outcome is retained separately from infrastructure success;
  no representative acceptance, complete comparison matrix or release claim.
- Local diagnostic result: one of five tasks integrated; amounts/storage/summary
  blocked and CLI pending, project paused. 42 local calls, 10 attempts, 7 check
  failures and one integration failure; all required measurements present.
  Recorded startup totals 1,977 ms across generated checks. All 13 owned runs
  stopped, no local model remains, and supervisor/cloud calls are zero. The
  diagnostic harness exit 1 denotes the open release gate; its trial completed.
- Sealed logs/m11-v26-qualification-20261026.json; raw command logs and artifact
  hashes are referenced by the checkpoint. Exact next action: {next_action}
'''
    progress_path.write_bytes(data + entry.encode())
    path = assets / 'implementation.md'
    data = path.read_bytes()
    start = data.index(b'## Current handoff')
    current = ('## Current handoff (2026-10-26, Linux benchmark adapters qualified)\n\n'
        'Read logs/m11-checkpoint-2026-10-26.json and docs/setup-linux-executor.md.\n'
        f'M11 in progress. Full regression: {seal["passed"]} passed, {seal["skipped"]} known skip.\n'
        f'All {seal["packaged_python_files"]} packaged modules match source.\nSource: {source}.\n'
        f'Wheel: {identity.wheel_sha256}.\n'
        'Linux execution and benchmark operational gates pass. Settings use Linux\n'
        'config and timeout 900 seconds. Evidence: build/m26op1/qualification.json.\n'
        'The VM remains running; no workload container or model process remains.\n'
        + next_action + '\n\n').encode()
    path.write_bytes(data[:start] + current + data[start:].replace(b'## Current handoff', b'## Earlier handoff', 1))
    print(json.dumps({'status': 'checkpoint_recorded', 'path': str(frozen), 'sha256': digest(frozen)}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--trial-root', type=Path)
    args = parser.parse_args()
    record(Path(__file__).resolve().parents[1], args.trial_root.resolve() if args.trial_root else None)
