"""Run one bounded URL diagnostic under the retained M46 qualification."""
import argparse
import asyncio
import ctypes
import json
import os
import sys
from ctypes import wintypes
from datetime import UTC, datetime

from audit_m46_url2_prerequisites import ROOT, SOURCE, SEALS, check_hash, digest, read, require
from qualify_m39_candidate import CompletionBudget, QualificationFactory
from localforge.benchmarks.catalog import load_project, manifest_hash
from localforge.benchmarks.harness import (
    BenchmarkHarness, Configuration, LiveExecutor, PrerequisiteBlocked, matrix,
)
from localforge.benchmarks.operations import operational_qualification
from localforge.config import Settings
from localforge.models.profiles import CANDIDATE_MODEL

EVIDENCE = ROOT / 'logs/m11-v46-url2-20261105T202601Z'
COHORT = ROOT / 'build/m46u2'
CONFIG = ROOT / 'docs/linux-executor-9b-qualification.toml'
OPERATIONS = ROOT / 'build/m46op-20261104-approved/qualification.json'
SETTINGS = '4551409b16e6f9afb1e4c7a1128fe0f7b9f10d8fc41f8aab9ab8e4c32c628366'
PROFILE = 'f8495fd788eb307074fde5e2ecf8042b0da54abee6c75a663f2f9766bbda091e'
TRIAL_KEY = 'url_shortener/w1-s1-r1-a0/r001'
SELECTION = ('url_shortener', Configuration(workers=1, reviewer=True, supervisor=False), 1)
LIMIT = 7200


def utc():
    return datetime.now(UTC)


def exclusive(path, value):
    with path.open('x', encoding='utf-8') as stream:
        json.dump(value, stream, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())


def check_fresh():
    require(not os.path.lexists(COHORT), f'trial root exists: {COHORT}')
    require(not os.path.lexists(EVIDENCE / 'process.json'), 'runner record already exists')
    uuid = 'a' * 32
    path = (COHORT / TRIAL_KEY / 'state/projects' / uuid / 'worktrees' / uuid / uuid / uuid / '.git').resolve()
    require(path.is_relative_to(ROOT) and len(str(path)) < 250, f'worktree path too long: {path}')
    return path


def prerequisites():
    worktree = check_fresh()
    retained = read(EVIDENCE / 'retained.json')
    require(retained['status'] == 'passed' and retained['seals'] == SEALS
            and retained['distinct_bound_artifacts'] == 336, 'retained audit missing')
    for name, pin in SEALS.items():
        check_hash(ROOT / name, pin)
    settings = Settings.from_toml(CONFIG)
    require(not settings.supervisor.automatic and settings.supervisor.max_calls_per_project == 0,
            'supervisor policy changed')
    executor = LiveExecutor(assets_root=ROOT, settings=settings, allow_supervisor=False, timeout_seconds=LIMIT)
    require(executor.executor_sha256 == SOURCE and executor.settings_sha256 == SETTINGS,
            f'identity drift: source={executor.executor_sha256}, settings={executor.settings_sha256}')
    require(CANDIDATE_MODEL.fingerprint == PROFILE, f'profile drift: {CANDIDATE_MODEL.fingerprint}')
    spec = load_project(SELECTION[0])
    fixture = manifest_hash(spec)
    previous = ROOT / 'build/m46url1' / TRIAL_KEY / 'record.json'
    require(fixture == read(previous)['fixture_hash'], f'fixture drift: {fixture}')
    executor.preflight(spec, SELECTION[1])
    require(operational_qualification(OPERATIONS, executor_sha256=SOURCE,
            settings_sha256=SETTINGS, execution_backend='linux_docker')['passed'], 'operational gate failed')
    require(executor.shared.server is None, 'preflight started a model')
    return executor, fixture, worktree


def process_identity():
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.GetCommandLineW.restype = wintypes.LPWSTR
    kernel.GetProcessTimes.argtypes = (wintypes.HANDLE, *(ctypes.POINTER(wintypes.FILETIME),) * 4)
    creation, exit_time, system, user = (wintypes.FILETIME() for _ in range(4))
    if not kernel.GetProcessTimes(kernel.GetCurrentProcess(), ctypes.byref(creation),
                                 ctypes.byref(exit_time), ctypes.byref(system), ctypes.byref(user)):
        raise ctypes.WinError(ctypes.get_last_error())
    ticks = (creation.dwHighDateTime << 32) | creation.dwLowDateTime
    created = datetime.fromtimestamp((ticks - 116444736000000000) / 10_000_000, UTC)
    return dict(pid=os.getpid(), parent_pid=os.getppid(), process_creation_utc=created.isoformat(),
                windows_creation_filetime=ticks, executable=sys._base_executable,
                command=kernel.GetCommandLineW())


class DeadlineBudget(CompletionBudget):
    def __init__(self, root, identity, deadline, stop):
        super().__init__(root, identity)
        self.deadline = deadline
        self.stop = stop

    def reserve(self, request):
        if utc() >= self.deadline:
            if not self.stop.done():
                self.stop.set_result('benchmark_timeout')
            raise PrerequisiteBlocked('benchmark_timeout')
        if self.count >= 512 and not self.stop.done():
            self.stop.set_result('local_call_cap')
        super().reserve(request)


class BoundedExecutor:
    def __init__(self, executor, stop, deadline):
        self.executor = executor
        self.settings = executor.settings
        self.stop = stop
        self.deadline = deadline

    async def __call__(self, *args):
        remaining = (self.deadline - utc()).total_seconds()
        if remaining <= 0:
            raise PrerequisiteBlocked('benchmark_timeout')
        task = asyncio.create_task(self.executor(*args))
        try:
            done, _ = await asyncio.wait((task, self.stop), timeout=remaining,
                                         return_when=asyncio.FIRST_COMPLETED)
            if self.stop in done:
                raise PrerequisiteBlocked(self.stop.result())
            if task in done:
                return task.result()
            raise PrerequisiteBlocked('benchmark_timeout')
        finally:
            if not task.done():
                task.cancel()
                try:
                    await self.executor.close()
                finally:
                    try:
                        await task
                    except asyncio.CancelledError:
                        pass


async def watch_stop(stop):
    while not stop.done():
        if (EVIDENCE / 'stop.requested').is_file():
            stop.set_result('user_stop')
            return
        await asyncio.sleep(0.5)


async def main(preflight):
    executor, fixture, worktree = prerequisites()
    try:
        if preflight:
            print(json.dumps(dict(status='passed', fixture_sha256=fixture, worktree_git=str(worktree),
                                  path_length=len(str(worktree)), model_calls=0)), flush=True)
            return
        launch = read(EVIDENCE / 'launch.json')
        require(launch['root'] == str(COHORT) and launch['runner_sha256'] == digest(ROOT / 'scripts/qualify_m46_url2.py'),
                'launch root or runner changed')
        ready = EVIDENCE / 'readiness-pass.stdout.txt'
        check_hash(ready, launch['readiness_sha256'])
        audit = read(ready)
        require(audit['status'] == 'passed' and audit['settings_sha256'] == SETTINGS
                and audit['vm_id'] == '55bb758d-380f-416a-9245-8494931a4495'
                and audit['remaining_containers'] == [] and audit['model_calls'] == audit['cloud_calls'] == 0,
                'live readiness prerequisites failed')
        start = datetime.fromisoformat(launch['started_utc'])
        deadline = datetime.fromisoformat(launch['deadline_utc'])
        remaining = (deadline - utc()).total_seconds()
        require((deadline - start).total_seconds() == LIMIT and 0 < remaining <= LIMIT, 'invalid deadline')
        process = process_identity()
        proxy_file = EVIDENCE / 'launch-process.json'
        for _ in range(50):
            if proxy_file.is_file():
                try:
                    proxy = read(proxy_file)
                except json.JSONDecodeError:
                    pass
                else:
                    break
            await asyncio.sleep(0.1)
        else:
            raise ValueError('launch process identity was not recorded')
        require(proxy['launch_pid'] in (process['pid'], process['parent_pid']),
                'runner is not the process started by the launcher')
        COHORT.mkdir(exist_ok=False)
        exclusive(EVIDENCE / 'process.json', dict(**process, **launch, runner_started_utc=utc().isoformat()))
        identity = dict(implementation_sha256=SOURCE, settings_sha256=SETTINGS, profile_sha256=PROFILE,
                        fixture_sha256=fixture, qualification_runner_sha256=launch['runner_sha256'],
                        operational_qualification=OPERATIONS.relative_to(ROOT).as_posix(),
                        operational_qualification_sha256=digest(OPERATIONS), authorization='one fresh M46 URL diagnostic',
                        qualification_only=True, diagnostic_only=True, cloud_calls_authorized=False,
                        local_completions_per_project=512, trial_timeout_seconds=LIMIT,
                        workers=1, inference_slots=1, sandbox_slots=1, reviewer=True, supervisor=False,
                        worker_attempt_turns=32, attempts_per_task=3, context_tokens=8192,
                        worker_input_tokens=5888, max_output_tokens=2048, safety_margin_tokens=256,
                        worker_prompt='worker-v16', reviewer_prompt='reviewer-v3', deadline_utc=deadline.isoformat())
        exclusive(COHORT / 'candidate-identity.json', identity)
        stop = asyncio.get_running_loop().create_future()
        budget_root = COHORT / 'qualification-budgets'
        budget_root.mkdir()
        budget = DeadlineBudget(budget_root, identity, deadline, stop)
        executor.shared = QualificationFactory(ROOT, settings=executor.settings,
                                               execution_backend='linux_docker', budget=budget)
        harness = BenchmarkHarness(root=COHORT, executor=BoundedExecutor(executor, stop, deadline),
                                   execution='live', operations_evidence=OPERATIONS)
        budget.activate(TRIAL_KEY)
        print(json.dumps(dict(starting=TRIAL_KEY, deadline_utc=deadline.isoformat())), flush=True)
        watcher = asyncio.create_task(watch_stop(stop))
        try:
            records = await harness.run([SELECTION], max_trials=1)
        finally:
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)
        exclusive(COHORT / 'summary.json', harness.summary(matrix()))
        print(json.dumps(dict(status=records[0].status, reason=records[0].reason, reservations=budget.count)), flush=True)
    finally:
        await executor.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--preflight', action='store_true')
    asyncio.run(main(parser.parse_args().preflight))
