"""Seal the qualified guided-repair implementation and its local-only baseline."""
import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from xml.etree import ElementTree

from localforge.benchmarks.harness import implementation_hash
from localforge.benchmarks.operations import operational_qualification
from localforge.config import Settings
from localforge.conductor.recovery_records import SandboxOwnershipRecord, read_record
from localforge.linux_executor.contracts import load_identity, require_benchmark_qualification, require_qualification
from localforge.supervisor.codex_subscription import CATALOG_PATH, CATALOG_SHA256, QUALIFIED_CODEX_BINARIES


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    assets=Path(__file__).resolve().parents[1]
    vm=assets/'build/linux-vm'
    source=implementation_hash()
    identity=load_identity(vm/'runtime/identity.json')
    require_qualification(vm,identity)
    operation_path=assets/'build/m36op1/qualification.json'
    operation=json.loads(operation_path.read_bytes())
    settings_hash=operation['settings_sha256']
    require_benchmark_qualification(vm,executor_sha256=source,settings_sha256=settings_hash)
    assert operational_qualification(operation_path,executor_sha256=source,
        settings_sha256=settings_hash,execution_backend='linux_docker')['passed']
    config=assets/'docs/linux-executor-guided-pilot.toml'
    settings=Settings.from_toml(config)
    binary=Path(settings.supervisor.codex_command)
    assert digest(binary)==QUALIFIED_CODEX_BINARIES['codex-cli 0.156.1']
    assert digest(CATALOG_PATH)==CATALOG_SHA256
    assert Settings().supervisor.max_guided_repairs_per_task==0
    assert settings.supervisor.max_guided_repairs_per_task==1
    seal_path=assets/'logs/m11-v36-execution-seal-20261101.json'
    seal=json.loads(seal_path.read_bytes());assert seal['implementation_sha256']==source
    wheel=assets/'build/m11-wheel-v36-20261101/localforge-0.1.0.dev0-py3-none-any.whl'
    assert digest(wheel)==identity.wheel_sha256
    suites={}
    for name,file in [('full','m11-v36-full-final-20261101.xml'),('focused','m11-v36-final-focused3-20261101.xml')]:
        suite=ElementTree.parse(assets/'logs'/file).find('.//testsuite')
        assert suite is not None and suite.attrib['errors']=='0' and suite.attrib['failures']=='0'
        suites[name]=suite.attrib
    root=assets/'build/m36matrix1'
    summary=json.loads((root/'summary.json').read_bytes())
    assert summary['completed']==1 and len(summary['results'])==1
    trial=summary['results'][0];metrics=trial['metrics']
    assert trial['trial']=='expense_cli/w1-s1-r1-a0/r001'
    assert metrics['executor_sha256']==source and metrics['settings_sha256']==settings_hash
    assert metrics['supervisor_calls']==0 and not metrics['unavailable_measurements']
    state=root/trial['trial']/'state'
    report=state/metrics['report_path'];assert digest(report)==metrics['report_sha256']
    owners=list(state.glob('projects/*/sandbox-runs/*/ownership.json'));assert owners
    assert all(read_record(path,'sandbox_ownership',SandboxOwnershipRecord,
        state_root=path.parent.parent.parent).state=='stopped' for path in owners)
    with sqlite3.connect((state/'localforge.sqlite3').as_uri()+'?mode=ro',uri=True) as db:
        assert db.execute('SELECT count(*) FROM supervised_repairs').fetchone()[0]==0
        assert db.execute("SELECT count(*) FROM model_calls WHERE role='supervisor'").fetchone()[0]==0
        policy=json.loads(db.execute('SELECT supervisor_policy_json FROM projects').fetchone()[0])
        assert policy['enabled'] is False
    audit_path=assets/'logs/m11-v36-post-baseline-audit-20261101.json'
    audit=json.loads(audit_path.read_bytes())
    assert audit['status']=='passed' and not audit['remaining_containers']
    assert audit['settings_sha256']==settings_hash
    process_path=assets/'logs/m11-v36-final-processes-20261101.json'
    processes=json.loads(process_path.read_bytes());assert not processes['processes']
    pointer=assets/'logs/m11-checkpoint-2026-10-26.json'
    previous=json.loads(pointer.read_bytes())
    assert digest(assets/'docs/localforge-approved-plan.md')==previous['approved_plan_sha256']
    snapshot=assets/'logs/m11-v36-local-baseline-snapshot-20261101.json'
    prior=assets/'logs/m11-checkpoint-before-v36-20261101.json'
    execution_snapshot=assets/'logs/m11-v36-execution-attestation-snapshot-20261101.json'
    operation_snapshot=assets/'logs/m11-v36-operation-pointer-snapshot-20261101.json'
    files=[config,seal_path,wheel,operation_path,
        vm/'q36-1/qualification.json',audit_path,process_path,report,state.parent/'record.json',*owners,
        assets/'tests/m11/test_supervised_repair.py',assets/'tests/m11/test_supervised_repair_runtime.py',
        assets/'scripts/inspect_m11_wheel_v36.py',assets/'scripts/audit_linux_executor.py',Path(__file__).resolve(),
        assets/'docs/m11-v36-supervised-repair-design.md',assets/'docs/m11-v36-pilot.md',
        assets/'logs/m11-v36-pilot-authorization-20261101.json',assets/'logs/m11-v36-pilot-preflight-20261101.log']
    files+=list(state.glob('projects/*/model-audits/*.json'))+list(state.glob('projects/*/repair-feedback/*.json'))
    files+=[assets/'logs'/name for name in ('m11-v36-full-final-20261101.xml','m11-v36-full-final-20261101.log',
        'm11-v36-final-focused3-20261101.xml','m11-v36-final-focused3-20261101.log',
        'm11-v36-package-20261101.log','m11-v36-linux-qualification-20261101.log',
        'm11-v36-linux-operations-20261101.log','m11-v36-local-baseline-20261101.log')]
    assert all(path.is_file() for path in files)
    with prior.open('xb') as output:output.write(pointer.read_bytes())
    with snapshot.open('xb') as output:output.write((root/'summary.json').read_bytes())
    with execution_snapshot.open('xb') as output:output.write((vm/'qualification.json').read_bytes())
    with operation_snapshot.open('xb') as output:output.write((vm/'benchmark-qualification.json').read_bytes())
    files += [prior,snapshot,execution_snapshot,operation_snapshot]
    record={'schema_version':1,'milestone':'M11','status':'in_progress',
        'source_cohort':'v36-bounded-supervisor-decision-consumer','updated_at':datetime.now(UTC).isoformat(),
        'implementation_sha256':source,'settings_sha256':settings_hash,
        'approved_plan_sha256':previous['approved_plan_sha256'],'wheel_sha256':identity.wheel_sha256,
        'packaged_python_file_count':seal['packaged_python_files'],'all_packaged_python_matches_source':True,
        'full_validation':{'exit_code':0,'junit':suites['full'],'passed':seal['passed'],'skipped':seal['skipped']},
        'focused_validation':{'exit_code':0,'junit':suites['focused']},
        'execution_qualification':'passed','operational_qualification':'passed',
        'linux_identity':identity.model_dump(mode='json'),
        'quality_summary':summary,'release_gate_passed':False,'local_baseline_supervisor_calls':0,
        'live_supervisor_test':'not_run_in_this_record','guided_cap_default':0,'prepared_pilot_guided_cap':1,
        'prepared_codex_binary_sha256':digest(binary),'prepared_codex_catalog_sha256':CATALOG_SHA256,
        'final_audit':audit,'process_inventory':processes,'owned_runs_stopped':len(owners),
        'pending_processes':['intentional dedicated VM; no model or workload container'],
        'prior_checkpoint':prior.relative_to(assets).as_posix(),
        'artifact_sha256':{path.relative_to(assets).as_posix():digest(path) for path in files},
        'pilot_authorization':'logs/m11-v36-pilot-authorization-20261101.json',
        'exact_next_action':'Run only the one explicitly authorized supervised pilot in docs/m11-v36-pilot.md; '
            'do not repeat or broaden cloud trials. Representative acceptance, reproducibility and the full comparison matrix remain open.'}
    encoded=(json.dumps(record,indent=2)+'\n').encode()
    frozen=assets/'logs/m11-v36-qualification-20261101.json'
    with frozen.open('xb') as output:output.write(encoded)
    pointer.write_bytes(encoded)
    print(json.dumps({'status':'qualified_local_baseline_sealed','path':str(frozen),'sha256':digest(frozen)}))


if __name__=='__main__':main()
