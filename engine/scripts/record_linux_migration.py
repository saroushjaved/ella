"""Record the completed Linux execution phase and exact remaining M11 work."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from xml.etree import ElementTree

from localforge.benchmarks.harness import implementation_hash
from localforge.linux_executor.contracts import load_identity, require_qualification


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def record(assets):
    vm = assets / 'build/linux-vm'
    identity = load_identity(vm / 'runtime/identity.json')
    require_qualification(vm, identity)
    audit = json.loads((assets / 'logs/m11-linux-final-audit-20261026.json').read_bytes())
    if audit['status'] != 'passed' or audit['remaining_containers']:
        raise ValueError('final idle/health audit did not pass')
    checkpoint_path = assets / 'logs/m11-checkpoint-2026-10-26.json'
    previous_path = assets / 'logs/m11-checkpoint-pre-linux-migration-20261026.json'
    with previous_path.open('xb') as output:
        output.write(checkpoint_path.read_bytes())
    previous = json.loads(previous_path.read_bytes())
    retained = {}
    for name, expected in previous.get('artifact_sha256', {}).items():
        if name.startswith(('logs/', 'build/')):
            observed = digest(assets / name)
            if observed != expected:
                raise ValueError('retained historical evidence changed: ' + name)
            retained[name] = observed
    approved = digest(assets / 'docs/localforge-approved-plan.md')
    if approved != 'a45e8ffb31131b0f12606a233cecc54937e5c647011c96a0217896defb78e302':
        raise ValueError('original approved plan changed')
    suite = ElementTree.parse(assets / 'logs/m11-v25-clock-regression-20261026.xml').find('.//testsuite')
    names = [
        'build/linux-vm/qualification.json', 'build/linux-vm/qualification-live7/qualification.json',
        'build/linux-vm/runtime/identity.json', 'build/linux-vm/image-provenance.json',
        'logs/m11-linux-final-audit-20261026.json', 'logs/m11-linux-qualification-seal-20261026.json',
        'logs/m11-linux-live-qualification7-20261026.log', 'logs/m11-linux-vm-provisioning-20261026.json',
        'logs/m11-linux-management-switch-20261026.json',
        'logs/m11-v25-clock-regression-20261026.xml', 'logs/m11-v25-clock-regression-20261026.log',
        'logs/m11-v25-clock-wheel-build-20261026.log', 'logs/m11-v25-clock-wheel-inspection-20261026.log',
        'logs/m11-v25-final-lint-20261026.log', 'logs/m11-v25-final-compile-20261026.log',
        'docs/setup-linux-executor.md', 'docs/linux-executor.toml',
        'scripts/prepare_linux_vm.py', 'scripts/prepare_linux_seed.py', 'scripts/collect_linux_vm.py',
        'scripts/provision_localforge_hyperv.ps1', 'scripts/prepare_linux_management_switch.ps1',
        'scripts/linux/bootstrap.sh', 'scripts/linux/Dockerfile',
        'scripts/qualify_linux_executor.py', 'scripts/update_linux_manager.py',
        'scripts/seal_linux_qualification.py', 'scripts/audit_linux_executor.py',
    ]
    exact_next = (
        'Migrate the Linux benchmark prerequisite and source/settings-bound operational-evidence adapters. '
        'Keep the explicit Linux benchmark block until fresh fixed prerequisites and raw Linux lifecycle '
        'evidence are independently revalidated; add regressions. Qualify the resulting source/wheel '
        'as a new cohort before any quality trial. Preserve all prior roots, pins and VM/image identity. '
        'No Windows trust bypass, M9 repetition, or implicit cloud authorization.'
    )
    checkpoint = {'schema_version': 1, 'milestone': 'M11', 'status': 'in_progress',
        'source_cohort': 'v25-linux', 'updated_at': datetime.now(UTC).isoformat(),
        'implementation_sha256': implementation_hash(), 'approved_plan_sha256': approved,
        'wheel': str(assets / 'build/m11-wheel-v25-clock-20261026/localforge-0.1.0.dev0-py3-none-any.whl'),
        'wheel_sha256': identity.wheel_sha256, 'packaged_python_file_count': 107,
        'all_packaged_python_matches_source': True,
        'full_validation': {'status': 'passed', 'exit_code': 0, 'passed': 1005, 'skipped': 1,
                            'junit': suite.attrib},
        'linux_execution': {'status': 'live_qualified', 'identity': identity.model_dump(mode='json'),
            'qualification': 'build/linux-vm/qualification.json', 'final_audit': audit,
            'vm_running': True, 'provisioning_adapter_connected': False, 'seed_attached': False},
        'historical_windows_launch': 'Application Control blocker retained; no security changes',
        'quality_trials_started': 0, 'model_calls': 0, 'cloud_calls': 0,
        'linux_benchmark_adapter': 'pending', 'release_gate_passed': False,
        'scoped_lint': 'passed', 'compilation': 'passed',
        'broad_lint': 'failed: existing unrelated style debt plus one now-fixed new helper import block; no broad cleanup',
        'pending_processes': ['intentional dedicated Hyper-V VM; no workload containers or model process'],
        'previous_checkpoint': previous_path.relative_to(assets).as_posix(),
        'retained_historical_artifact_sha256': retained,
        'artifact_sha256': {name: digest(assets / name) for name in names}, 'exact_next_action': exact_next}
    sealed = assets / 'logs/m11-linux-migration-v25-20261026.json'
    with sealed.open('x', encoding='utf-8') as output:
        output.write(json.dumps(checkpoint, indent=2) + '\n')
    checkpoint_path.write_text(json.dumps(checkpoint, indent=2) + '\n', encoding='utf-8')

    progress_path = assets / 'progress.md'
    data = progress_path.read_bytes()
    start, end = data.index(b'## Exact next action'), data.index(b'## 2026-09-23', data.index(b'## Exact next action'))
    data = data[:start] + ('## Exact next action\n\nRead logs/m11-checkpoint-2026-10-26.json and docs/setup-linux-executor.md.\n'
        'The Ubuntu VM/rootless Docker backend is provisioned and live-qualified at v25-linux.\n'
        + exact_next + '\n\n').encode() + data[end:]
    data = data.replace(b'M0\xe2\x80\x93M10 complete; native launch trust blocked; representative acceptance and release gates pending',
        b'M0\xe2\x80\x93M10 complete; Linux executor qualified; benchmark adapter, representative acceptance and release gates pending', 1)
    entry = f'''
## 2026-10-26 — v25 Linux executor provisioned and live-qualified

- Timestamp: {checkpoint['updated_at']}. M11 remains in_progress. Recovered the
  approved Ubuntu VM + Docker migration, verified Hyper-V after restart, and
  resumed interrupted downloads and regression. No architecture change beyond
  the approved Linux amendment; original approved-plan SHA remains unchanged.
- Provisioned VM {identity.vm_id}, four CPUs/8GiB/80GiB dynamic VHDX. Signed
  Ubuntu release20261017 disk verified and converted with checksum-pinned QEMU;
  virtual contents compare identical. Cleared the unsupported NTFS sparse flag
  without changing disk bytes. Preserved failed disks and setup diagnostics.
- Automatic dynamic-MAC internal-switch creation failed0x800700B7. Separate
  private-switch/static-MAC host-port creation succeeded. Used the recorded
  switch ID and ownership checks; no NIC reset, existing route/security change,
  or Windows Application Control bypass. Provisioning network/seed detached.
- Fixed bootstrap package/identity read permissions, copied the OS SSH client
  byte-identically to satisfy strict no-hardlink checks, retained ProgramData
  in its credential-free environment, and bounded a small guest-clock wait to
  five seconds. Strict result timestamps and host deadline remain unchanged.
  Added meaningful SSH environment and clock-skew regression coverage.
- Production files: inherited Linux executor/config/runtime/recovery wiring;
  this turn corrected linux_executor/transport.py and manager.py. Added setup,
  update, qualification/sealing/audit helpers, fixed guest fixtures, docs and
  explicit Linux TOML. All prior roots, model and image pins remain intact.
- Final full pytest command: .venv/Scripts/python.exe -m pytest tests -q
  -p no:cacheprovider --basetemp=build/m25-clock-regression
  --junitxml=logs/m11-v25-clock-regression-20261026.xml; exit0:
  1005pass/one known symlink privilege skip in468.60s. Earlier resumed full
  regression passed1003/one skip before the two host/clock corrections.
- Scoped Ruff and compilation passed. Offline uv wheel and isolated inspection
  passed; all107 packaged Python modules match source. Broad lint exposed
  unrelated existing style debt; retained separately, without mass cleanup.
- Trusted wheel installed through pinned admin SSH, with old wheel/identity
  preserved. Final wheel SHA{identity.wheel_sha256}; manager SHA
  {identity.manager_sha256}; source SHA{checkpoint['implementation_sha256']}.
- scripts/qualify_linux_executor.py --root build/linux-vm/qualification-live7
  exit0: smoke/syntax/pytest/lint, isolation, denied host/outbound network,
  actual memory/process/CPU limits, output truncation, descendant timeout,
  source/policy/manager/result tampering, cancellation, recovered ownership and
  idempotent cleanup. Deliberate OOM retains environment_error classification;
  separate verified JSON confirms the expected resource denials.
- Recovery uses owner-lock release/reacquisition and a fresh adapter, plus full
  conductor restart regression. No physical host/VM power-loss test is claimed.
  Earlier failed qualification roots1–6 remain; root5 passed the smaller probe
  set, root6 failed in the new tamper helper, and root7 is the final full set.
- seal_linux_qualification.py exit0 published current source/identity/image/
  artifact bindings at build/linux-vm/qualification.json after package and full
  regression verification. audit_linux_executor.py exit0: health and production
  environment selection pass, no workload containers, benchmark gate closed.
- Dedicated VM intentionally remains running; no pending exec, model or cloud
  process. Zero generated benchmark execution, zero model/cloud calls. Sealed
  logs/m11-linux-migration-v25-20261026.json; checkpoint retains historical raw
  log/build artifact hash verification. No implementation commit/cleanup.
- Exact next action: {exact_next}
'''
    progress_path.write_bytes(data + entry.encode('utf-8'))
    handoff_path = assets / 'implementation.md'
    data = handoff_path.read_bytes()
    start = data.index(b'## Current handoff')
    current = ('## Current handoff (2026-10-26, Linux execution qualified)\n\n'
        'Read logs/m11-checkpoint-2026-10-26.json and docs/setup-linux-executor.md.\n'
        'M11 in_progress. Ubuntu Hyper-V VM/rootless Docker backend now live-qualified.\n'
        'Full1005pass/one known skip; inspected wheel107modules equals source.\n'
        f'Source{checkpoint["implementation_sha256"]}.\n'
        f'Wheel{identity.wheel_sha256}.\n'
        'Current attestation build/linux-vm/qualification.json; fixed full probe root7.\n'
        'VM intentionally running, provisioning NIC/seed detached; no containers,\n'
        'model/cloud calls or pending exec. Historical Windows trust blocker retained.\n'
        + exact_next + '\n\n').encode()
    data = data[:start] + current + data[start:].replace(b'## Current handoff', b'## Earlier handoff', 1)
    handoff_path.write_bytes(data)
    print(json.dumps({'status': 'checkpoint_recorded', 'sealed_record': str(sealed),
                      'sealed_sha256': digest(sealed), 'retained_artifacts_verified': len(retained)}))


if __name__ == '__main__':
    record(Path(__file__).resolve().parents[1])
