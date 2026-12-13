"""Publish a current Linux attestation after regression and package validation."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from localforge.benchmarks.harness import implementation_hash
from localforge.benchmarks.operations import REQUIRED_TESTS
from localforge.linux_executor.contracts import load_identity, require_qualification


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def seal(assets, root, wheel, regression_xml, regression_log):
    vm = assets / 'build/linux-vm'
    prefix = root.relative_to(vm).as_posix()
    identity = load_identity(vm / 'runtime/identity.json')
    require_qualification(root, identity)
    cases = ElementTree.parse(regression_xml).findall('.//testcase')
    if not cases or any(case.find(tag) is not None for case in cases for tag in ('failure', 'error')):
        raise ValueError('regression is incomplete or failed')
    skipped = [case for case in cases if case.find('skipped') is not None]
    if len(skipped) > 1 or any(case.attrib['name'] != 'test_symlink_in_exchange_is_rejected_when_supported' for case in skipped):
        raise ValueError('unexpected regression skip')
    names = {case.attrib['name'].split('[')[0] for case in cases if case.find('skipped') is None}
    required = {*REQUIRED_TESTS, 'test_ssh_transport_preserves_windows_programdata_without_credentials',
                'test_linux_manager_waits_for_small_clock_skew_and_rejects_large_skew',
                'test_linux_operations_revalidate_raw_evidence',
                'test_linux_benchmark_pointer_is_bound_to_owned_assets_and_current_pins',
                'test_linux_startup_metrics_reject_wrong_identity_or_invalid_duration',
                'test_required_inspection_reads_all_pages_before_unlocking',
                'test_partial_inspection_cannot_unlock_or_skip_bytes',
                'test_inspection_pagination_preserves_turn_limit',
                'test_inspection_rejects_invalid_page_receipt',
                'test_current_source_checks_offer_only_validated_finish',
                'test_provider_cannot_bypass_source_bound_finish',
                'test_source_change_invalidates_prior_passing_finish_checks',
                'test_failed_optional_check_prevents_forced_finish',
                'test_finish_still_validates_completion_declarations',
                'test_worker_finish_retains_frozen_and_integration_verification'}
    if not required.issubset(names):
        raise ValueError('required recovery/transport/clock regressions are missing')
    source_root = assets / 'src'
    with zipfile.ZipFile(wheel) as archive:
        files = [name for name in archive.namelist() if name.startswith('localforge/') and name.endswith('.py')]
        if not files or any(archive.read(name) != (source_root / name).read_bytes() for name in files):
            raise ValueError('package differs from current source')
        if {path.relative_to(source_root).as_posix() for path in (source_root / 'localforge').rglob('*.py')} != set(files):
            raise ValueError('package omits source modules')
    if digest(wheel) != identity.wheel_sha256:
        raise ValueError('guest did not install the current qualified wheel')
    validation = root / 'host-validation'
    validation.mkdir(exist_ok=False)
    shutil.copyfile(regression_xml, validation / 'regression.xml')
    shutil.copyfile(regression_log, validation / 'regression.log')
    (validation / 'package.json').write_text(json.dumps({'wheel_sha256': digest(wheel),
        'packaged_python_files': len(files), 'all_modules_match': True,
        'implementation_sha256': implementation_hash(), 'passed': len(cases) - len(skipped),
        'skipped': len(skipped)}, indent=2) + '\n', encoding='utf-8')
    record = json.loads((root / 'qualification.json').read_bytes())
    record['artifact_sha256'] = {prefix + '/' + name: value for name, value in record['artifact_sha256'].items()}
    for path in [root / 'qualification.json', *validation.iterdir()]:
        record['artifact_sha256'][path.relative_to(vm).as_posix()] = digest(path)
    destination = vm / 'qualification.json'
    # Never replace a prior attestation without retaining it.
    if destination.exists():
        previous = vm / ('qualification-before-' + digest(destination) + '.json')
        with previous.open('xb') as output:
            output.write(destination.read_bytes())
    destination.write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
    require_qualification(vm, identity)
    print(json.dumps({'status': 'linux_backend_qualified', 'implementation_sha256': implementation_hash(),
        'passed': len(cases) - len(skipped), 'skipped': len(skipped), 'packaged_python_files': len(files),
        'attestation_sha256': digest(destination), 'qualification_root': str(root)}, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', required=True, type=Path)
    parser.add_argument('--wheel', required=True, type=Path)
    parser.add_argument('--regression-xml', required=True, type=Path)
    parser.add_argument('--regression-log', required=True, type=Path)
    args = parser.parse_args()
    seal(Path(__file__).resolve().parents[1], args.root.resolve(), args.wheel.resolve(),
         args.regression_xml.resolve(), args.regression_log.resolve())
