"""Freeze M39 application qualification; this does not promote the candidate model."""
import hashlib
import json
import zipfile
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from xml.etree import ElementTree

from localforge.benchmarks.harness import implementation_hash
from localforge.benchmarks.operations import operational_qualification
from localforge.linux_executor.contracts import load_identity, require_benchmark_qualification, require_qualification
from localforge.models.profiles import CANDIDATE_MODEL


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def main():
    assets=Path(__file__).resolve().parents[1]
    source=implementation_hash()
    assert source=='e96e1a1005ec10c6c0900b20463d1ef2d191b8038925a61ee73828e2d2ea3d0a'
    vm=assets/'build/linux-vm'
    identity=load_identity(vm/'runtime/identity.json')
    require_qualification(vm,identity)
    operation=assets/'build/m39op1/qualification.json'
    op=json.loads(operation.read_bytes())
    require_benchmark_qualification(vm,executor_sha256=source,settings_sha256=op['settings_sha256'])
    assert operational_qualification(operation,executor_sha256=source,
        settings_sha256=op['settings_sha256'],execution_backend='linux_docker')['passed']
    prior=assets/'logs/m11-v38-qualification-20261101.json'
    historical=json.loads(prior.read_bytes())
    assert digest(assets/'docs/localforge-approved-plan.md')==historical['approved_plan_sha256']
    for name,expected in historical['artifact_sha256'].items():
        assert digest(assets/name)==expected,name
    suites={}
    for name,file in [('full','m11-v39-full-qualified-20261101.xml'),
        ('focused','m11-v39-qualification-focused-final-20261101.xml'),
        ('budget','m11-v39-budget-cap-20261101.xml')]:
        suite=ElementTree.parse(assets/'logs'/file).find('.//testsuite')
        assert suite is not None and suite.attrib['failures']==suite.attrib['errors']=='0'
        suites[name]=suite.attrib
    wheel=assets/'build/m11-wheel-v39-qualified-20261101/localforge-0.1.0.dev0-py3-none-any.whl'
    assert digest(wheel)==identity.wheel_sha256
    snapshot=assets/'build/m39-validated-source'
    assert not snapshot.exists()
    files=[prior,operation,wheel,vm/'q39-1/qualification.json',Path(__file__).resolve(),
        assets/'docs/linux-executor-9b-qualification.toml',
        assets/'docs/m11-v39-qualified-model-selection.md',
        assets/'docs/m11-model-profile-change-proposal.md',
        assets/'logs/m11-m39-profile-authorization-20261101.json',
        assets/'build/m39-model-candidate/artifact.json',assets/'scripts/qualify_m39_candidate.py',
        assets/'scripts/prepare_m39_model_candidate.py',assets/'scripts/inspect_m11_wheel_v39.py']
    with zipfile.ZipFile(wheel) as archive:
        modules=[name for name in archive.namelist() if name.startswith('localforge/') and name.endswith('.py')]
        assert len(modules)==111
        for name in modules:
            data=archive.read(name)
            assert data==(assets/'src'/name).read_bytes(),name
            path=snapshot/name
            path.parent.mkdir(parents=True,exist_ok=True)
            with path.open('xb') as output:
                output.write(data)
            files.append(path)
    for name,original in [('execution',vm/'qualification.json'),('operation-pointer',vm/'benchmark-qualification.json')]:
        path=assets/f'logs/m11-v39-{name}-snapshot-20261101.json'
        with path.open('xb') as output:
            output.write(original.read_bytes())
        files.append(path)
    files += [assets/'logs'/name for name in (
        'm11-v39-full-qualified-20261101.xml','m11-v39-full-qualified-20261101.log',
        'm11-v39-qualification-focused-final-20261101.xml','m11-v39-qualification-focused-final-20261101.log',
        'm11-v39-budget-cap-20261101.xml','m11-v39-budget-cap-20261101.log',
        'm11-v39-qualification-lint-final-20261101.log','m11-v39-qualified-wheel-20261101.log',
        'm11-v39-qualified-package-20261101.log','m11-v39-linux-update-20261101.log',
        'm11-v39-linux-qualification-20261101.log','m11-v39-execution-seal-20261101.json',
        'm11-v39-linux-operations-20261101.log')]
    record={'schema_version':1,'milestone':'M11','status':'in_progress',
        'source_cohort':'v39-approved-local-model-profile-qualification',
        'updated_at':datetime.now(UTC).isoformat(),'implementation_sha256':source,
        'settings_sha256':op['settings_sha256'],'wheel_sha256':identity.wheel_sha256,
        'approved_plan_sha256':historical['approved_plan_sha256'],'validation':suites,
        'packaged_python_modules':111,'all_packaged_python_matches_source':True,
        'execution_qualification':'passed','operational_qualification':'passed',
        'candidate_profile':asdict(CANDIDATE_MODEL),'profile_sha256':CANDIDATE_MODEL.fingerprint,
        'candidate_promotion':'pending_raw_representative_qualification',
        'default_profile_changed':False,'cloud_calls_in_v39':0,
        'historical_unknown_fence':'V36 unchanged; no release, settlement or resend',
        'release_gate_passed':False,'artifact_sha256':{
            path.relative_to(assets).as_posix():digest(path) for path in files},
        'exact_next_action':'Run only the approved initial local expense CLI pilot via scripts/qualify_m39_candidate.py '
            '--root build/m39candidate1; 900 seconds, 512 local completions, no cloud. '
            'Require actual acceptance before broader model qualification and conditional promotion.'}
    encoded=(json.dumps(record,indent=2)+'\n').encode()
    target=assets/'logs/m11-v39-execution-qualification-20261101.json'
    with target.open('xb') as output:
        output.write(encoded)
    (assets/'logs/m11-checkpoint-2026-10-26.json').write_bytes(encoded)
    print(json.dumps({'status':'application_qualified_candidate_unpromoted','path':str(target),
        'sha256':digest(target),'model_profile_sha256':CANDIDATE_MODEL.fingerprint}))


if __name__=='__main__':
    main()
