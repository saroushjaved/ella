"""Run the approved candidate through the ordinary live conductor; no supplied answers."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path

from localforge.benchmarks.harness import (
    BenchmarkHarness,
    Configuration,
    LiveExecutor,
    matrix,
)
from localforge.conductor.runtime import LocalRuntimeFactory
from localforge.config import Settings
from localforge.errors import WorkerLimitError
from localforge.models.profiles import CANDIDATE_MODEL
from localforge.security import inspect_directory, read_verified_regular_file
from localforge.security.paths import validate_relative_path


class CompletionBudget:
    def __init__(self,root,identity):
        self.root,self.identity = root.resolve(),identity
        self.directory = None
        self.count = 0

    def activate(self,scope):
        self.directory = self.root/validate_relative_path(scope)
        self.directory.mkdir(parents=True,exist_ok=True)
        inspect_directory(self.directory,trusted_root=self.root)
        self.count = 0
        for path in self.directory.glob('call-*.json'):
            raw,_,_ = read_verified_regular_file(path,trusted_root=self.root,max_bytes=4096)
            record = json.loads(raw)
            ordinal = record['ordinal']
            if (record['identity'] != self.identity or type(ordinal) is not int
                or not 1 <= ordinal <= 512 or path.name != f'call-{ordinal:04d}.json'):
                raise ValueError('candidate_budget_identity_mismatch')
            self.count = max(self.count,ordinal)
        if not 0 <= self.count <= 512:
            raise ValueError('candidate_budget_count_invalid')

    def reserve(self,request):
        if self.directory is None or self.count >= 512:
            raise WorkerLimitError('candidate qualification local completion cap reached')
        self.count += 1
        record = {'ordinal':self.count,'identity':self.identity,'call_id':str(request.call_id),
            'role':request.role.value,'source_hash':request.source_hash,'context_hash':request.context_hash}
        with (self.directory/f'call-{self.count:04d}.json').open('x',encoding='utf-8') as output:
            json.dump(record,output,sort_keys=True)
            output.flush()
            os.fsync(output.fileno())


class CappedProvider:
    def __init__(self,provider,budget):
        self.wrapped,self.budget = provider,budget
        self.provider,self.model = provider.provider,provider.model

    async def health(self):
        return await self.wrapped.health()

    async def complete(self,request,*,cancel):
        self.budget.reserve(request)
        return await self.wrapped.complete(request,cancel=cancel)


class QualificationFactory(LocalRuntimeFactory):
    def __init__(self,*args,budget,**kwargs):
        super().__init__(*args,allow_unqualified_model_profile=True,**kwargs)
        self.budget = budget
        self._cap_installed = False

    async def ready(self,state_root):
        await super().ready(state_root)
        if not self._cap_installed:
            original = self.server.provider
            self.server.provider = lambda: CappedProvider(original(),self.budget)
            self._cap_installed = True


async def main(args):
    assets = Path(__file__).resolve().parents[1]
    root = args.root.resolve()
    root.mkdir(parents=True,exist_ok=True)
    settings = Settings.from_toml(assets/'docs/linux-executor-9b-qualification.toml')
    assert not settings.supervisor.automatic and settings.supervisor.max_calls_per_project==0
    executor = LiveExecutor(assets_root=assets,settings=settings,allow_supervisor=False,timeout_seconds=900)
    identity = {'profile_sha256':CANDIDATE_MODEL.fingerprint,
        'implementation_sha256':executor.executor_sha256,'settings_sha256':executor.settings_sha256,
        'authorization':'logs/m11-m39-profile-authorization-20261101.json','cloud_calls_authorized':False,
        'qualification_only':True,'local_completions_per_project':512,'trial_timeout_seconds':900}
    identity_path = root/'candidate-identity.json'
    if identity_path.exists():
        raw,_,_ = read_verified_regular_file(identity_path,trusted_root=root,max_bytes=8192)
        if json.loads(raw) != identity:
            raise ValueError('candidate_qualification_identity_changed')
    else:
        with identity_path.open('x',encoding='utf-8') as output:
            json.dump(identity,output,indent=2)
    budget_root = root/'qualification-budgets'
    budget_root.mkdir(exist_ok=True)
    budget = CompletionBudget(budget_root,identity)
    executor.shared = QualificationFactory(assets,settings=settings,execution_backend='linux_docker',budget=budget)
    harness = BenchmarkHarness(root=root,executor=executor,execution='live',
        operations_evidence=assets/'build/m39op1/qualification.json')
    configuration = Configuration(workers=1,reviewer=True,supervisor=False)
    if args.all_repetitions:
        first = harness.journal.read_existing('expense_cli',configuration,1,'live')
        if first is None or first.result is None or not first.result.acceptance_success:
            raise ValueError('initial_candidate_pilot_has_not_passed')
        selections = [(name,cfg,rep) for name,cfg,rep in matrix()
            if cfg==configuration]
    else:
        selections = [('expense_cli',configuration,1)]
    try:
        for selection in selections:
            name,cfg,repetition = selection
            budget.activate(f'{name}/{cfg.key}/r{repetition:03d}')
            records = await harness.run([selection],max_trials=1)
            summary = harness.summary(matrix())
            summary['qualification_profile_sha256'] = CANDIDATE_MODEL.fingerprint
            (root/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
            if any(r.status!='complete' or r.result is None or not r.result.acceptance_success for r in records):
                print(json.dumps({'status':'candidate_quality_gate_open','local_calls':budget.count}),flush=True)
                break
    finally:
        await executor.close()


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=Path('build/m39candidate1'))
    parser.add_argument('--all-repetitions',action='store_true')
    asyncio.run(main(parser.parse_args()))
