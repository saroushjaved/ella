"""Qualify real guest cancellation/recovery plus conductor regression at one pin.

Run only after native executable trust works. No model or cloud call is made.
All state is fresh and retained. The output can be supplied to the benchmark's
--operations-evidence option; failed or incomplete probes produce no attestation.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from localforge.benchmarks.catalog import load_project
from localforge.benchmarks.harness import LiveExecutor, implementation_hash
from localforge.benchmarks.operations import operational_qualification
from localforge.benchmarks.preflight import prepare_probe, verify_native_prerequisite
from localforge.conductor.owner_lock import StateRootOwner
from localforge.conductor.recovery_records import (
    SandboxOwnershipRecord,
    write_sandbox_ownership,
)
from localforge.conductor.runtime import QUALIFIED_RUNNER_HASH
from localforge.errors import SandboxCancelledError
from localforge.models import CancellationToken
from localforge.profiles import build_python_profile
from localforge.sandbox import WindowsSandbox, prepare_sandbox_run
from localforge.sandbox.windows import _listed_instances, sandbox_config_xml


async def native_case(shared, spec, root, case):
    root.mkdir(parents=True, exist_ok=False)
    verifier, snapshot, image = await asyncio.to_thread(prepare_probe, shared, spec, root, hold_seconds=60)
    prepared = await asyncio.to_thread(prepare_sandbox_run, state_root=root, snapshot=snapshot,
        policy=build_python_profile(), command_ids=('pytest',), runtime_root=verifier.runtime_root,
        environment_entries=verifier.environment_entries, runner_path=verifier.runner_path,
        expected_runner_sha256=verifier.expected_runner_sha256, session_id=uuid4(), limits=verifier.limits)
    record = {'case': case, 'environment_sha256': image}
    if case == 'cancellation':
        entered = asyncio.Event()
        loop = asyncio.get_running_loop()

        class ObservedSandbox(WindowsSandbox):
            def _cli(self, *args, **kwargs):
                if args[0] == 'exec':
                    loop.call_soon_threadsafe(entered.set)
                return super()._cli(*args, **kwargs)

        backend = ObservedSandbox(prepared=prepared)
        token = CancellationToken()
        task = asyncio.create_task(backend.run(prepared.request, cancel=token))
        signal = asyncio.create_task(entered.wait())
        try:
            done, _ = await asyncio.wait({task, signal}, timeout=240, return_when=asyncio.FIRST_COMPLETED)
            if signal not in done or task.done():
                raise RuntimeError('native command did not remain active for cancellation')
            await asyncio.sleep(2)
            if task.done():
                raise RuntimeError('native command exited before cancellation')
            token.cancel('fixed operational cancellation probe')
            try:
                await task
            except SandboxCancelledError:
                record['observed_exception'] = 'SandboxCancelledError'
            else:
                raise RuntimeError('native cancellation was not observed')
        finally:
            signal.cancel()
            token.cancel('operational probe drain')
            await asyncio.gather(task, signal, return_exceptions=True)
    else:
        identity = str(prepared.request.run_id)
        backend = WindowsSandbox(prepared=prepared)
        reserved = False
        try:
            with StateRootOwner(root) as first:
                if identity in _listed_instances(await asyncio.to_thread(backend._cli, 'list')):
                    raise RuntimeError('native recovery ID already exists')
                write_sandbox_ownership(prepared.run_root, SandboxOwnershipRecord(
                    run_id=prepared.request.run_id, session_id=prepared.request.session_id,
                    attempt_id=prepared.request.attempt_id, request_hash=prepared.request.request_hash,
                    state='start_reserved', created_at=datetime.now(UTC)))
                reserved = True
                await asyncio.to_thread(backend._cli, 'start', '--id', identity,
                    '--config', sandbox_config_xml(prepared), timeout_seconds=180)
                if identity not in _listed_instances(await asyncio.to_thread(backend._cli, 'list')):
                    raise RuntimeError('native recovery guest was not created')
                record['first_owner_token'] = str(first.owner_token)
            # Release/reacquire the OS owner lock and construct a fresh adapter.
            # Durable SQLite/Git restart semantics are also checked below.
            with StateRootOwner(root) as second:
                recovered = WindowsSandbox(prepared=prepared)
                await asyncio.to_thread(recovered.stop_recovered_owned)
                before = (prepared.run_root / 'ownership.json').read_bytes()
                await asyncio.to_thread(recovered.stop_recovered_owned)
                if before != (prepared.run_root / 'ownership.json').read_bytes():
                    raise RuntimeError('native recovery was not idempotent')
                record.update(second_owner_token=str(second.owner_token), idempotent_repeat=True)
        finally:
            if reserved:
                with StateRootOwner(root):
                    await asyncio.to_thread(WindowsSandbox(prepared=prepared).stop_recovered_owned)
    record.update(cli=prepared.run_root / 'cli.ndjson', ownership=prepared.run_root / 'ownership.json')
    return record


async def run(args):
    root = args.root.resolve()
    root.mkdir(parents=True, exist_ok=False)
    executor = LiveExecutor(assets_root=args.assets_root, enable_fastapi_runtime=True,
        timeout_seconds=args.timeout_seconds)
    source = implementation_hash()
    records = []
    try:
        for index, name in enumerate(('expense_cli', 'url_shortener')):
            spec = load_project(name)
            await verify_native_prerequisite(shared=executor.shared, spec=spec, directory=root / f'p{index}',
                executor_sha256=source, settings_sha256=executor.settings_sha256)
            for case in ('cancellation', 'recovery'):
                print(json.dumps({'profile': name, 'probe': case}), flush=True)
                records.append(await native_case(executor.shared, spec, root / f'n{index}{case[0]}', case))
        xml = root / 'regression.xml'
        command = [sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider',
            'tests/m10/test_control.py', 'tests/m10/test_recovery.py',
            '--basetemp', str(root / 'tests'), '--junitxml', str(xml)]
        with (root / 'regression.log').open('wb') as log:
            result = await asyncio.to_thread(subprocess.run, command, cwd=args.assets_root,
                stdout=log, stderr=subprocess.STDOUT, timeout=600, check=False)
        if result.returncode:
            raise RuntimeError('operational regression failed')
        if implementation_hash() != source:
            raise RuntimeError('source changed during operational qualification')
        artifacts = {'regression.xml': hashlib.sha256(xml.read_bytes()).hexdigest()}
        for record in records:
            for key in ('cli', 'ownership'):
                path = record[key]
                record[key] = path.relative_to(root).as_posix()
                artifacts[record[key]] = hashlib.sha256(path.read_bytes()).hexdigest()
        document = {'schema_version': 1, 'execution': 'native', 'executor_sha256': source,
            'settings_sha256': executor.settings_sha256, 'runner_sha256': QUALIFIED_RUNNER_HASH,
            'regression_xml': 'regression.xml', 'native': records, 'artifact_sha256': artifacts,
            'created_at': datetime.now(UTC).isoformat(), 'model_calls': 0, 'cloud_calls': 0}
        path = root / 'qualification.json'
        path.write_text(json.dumps(document, indent=2) + '\n', encoding='utf-8')
        result = operational_qualification(path, executor_sha256=source, settings_sha256=executor.settings_sha256)
        if not result['passed']:
            raise RuntimeError(result['reason'])
        print(json.dumps(result), flush=True)
    finally:
        await executor.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True, help='Fresh short workspace build path')
    parser.add_argument('--assets-root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--timeout-seconds', type=int, default=7200, help='Must match benchmark settings')
    asyncio.run(run(parser.parse_args()))
