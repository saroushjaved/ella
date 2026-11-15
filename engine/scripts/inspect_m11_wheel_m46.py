"""Inspect the M46 wheel in isolation, including exact source/snapshot equality."""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import subprocess
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('wheel', type=Path)
    args = parser.parse_args()
    wheel = args.wheel.resolve(strict=True)
    root = Path(__file__).resolve().parents[1]
    snapshot = root / 'build/m46-source-20261104-approved'
    with zipfile.ZipFile(wheel) as archive:
        members = archive.namelist()
        modules = {name for name in members if name.startswith('localforge/') and name.endswith('.py')}
        source_modules = {path.relative_to(root / 'src').as_posix()
            for path in (root / 'src/localforge').rglob('*.py')}
        assert modules == source_modules, 'wheel_module_set_differs_from_source'
        for name in members:
            if name.startswith('localforge/') and name.endswith(('.py', '.json')):
                assert archive.read(name) == (root / 'src' / name).read_bytes() == (snapshot / name).read_bytes(), name
        required = ['localforge/models/profiles.py', 'localforge/supervisor/_codex_diagnostics.py',
            'localforge/mcp/server.py', 'localforge/mcp/transport.py',
            'localforge/benchmarks/harness.py', 'localforge/benchmarks/telemetry.py',
            'localforge/benchmarks/preflight.py', 'localforge/benchmarks/operations.py',
            'localforge/conductor/feedback.py', 'localforge/conductor/guidance.py', 'localforge/conductor/inspection.py',
            'localforge/conductor/repair_inputs.py',
            'localforge/verification/excerpts.py',
            'localforge/benchmarks/resources.py', *[f'localforge/benchmarks/projects/{name}.json'
                for name in ('expense_cli', 'url_shortener', 'job_service')]]
        assert all(member in members for member in required), 'wheel_missing_m11_components'
        metadata = archive.read(next(name for name in members if name.endswith('.dist-info/METADATA'))).decode()
        assert [line for line in metadata.splitlines() if line.startswith('Requires-Dist:')] == [
            'Requires-Dist: pydantic==2.13.5'], 'unexpected_production_dependencies'
    sys.path.insert(0, str(wheel))
    import localforge
    from localforge.config import SupervisorSettings
    from localforge.domain.project import SupervisorPolicySnapshot
    from localforge.domain.attempt import AttemptKind
    from localforge.persistence.migrations import SCHEMA_VERSION
    assert SupervisorSettings().max_guided_repairs_per_task == 0
    assert SupervisorPolicySnapshot.model_fields['max_guided_repairs_per_task'].default == 0
    assert AttemptKind.SUPERVISOR_REPAIR.value == 'supervisor_repair'
    assert SCHEMA_VERSION == 3
    from localforge.models.profiles import BASELINE_MODEL, CANDIDATE_MODEL
    assert BASELINE_MODEL.context == 4096 and CANDIDATE_MODEL.context == 8192
    assert CANDIDATE_MODEL.gpu_layers == 23 and CANDIDATE_MODEL.thinking_budget == 512
    assert SupervisorSettings().max_guided_repairs_per_task == 0
    from localforge.supervisor._codex_diagnostics import CodexTransportFailure, FailureStage
    diagnostic = CodexTransportFailure('safe summary', FailureStage.EXIT,
        stdout=b'private test source', stderr=b'stream disconnected private token', returncode=7)
    assert diagnostic.diagnostics['stage'] == 'process_exit'
    assert diagnostic.diagnostics['hint'] == 'stream_disconnected'
    assert 'private' not in str(diagnostic.diagnostics)
    from localforge.agents import WorkerSession
    from localforge.agents.prompts import WORKER_PROMPT_VERSION, worker_tool_guide
    from localforge.benchmarks.catalog import MANIFEST_HASHES, load_project
    from localforge.benchmarks.operations import operational_qualification
    from localforge.benchmarks.telemetry import collect_verification_duration
    from localforge.benchmarks.harness import metrics_from_report
    assert callable(collect_verification_duration)
    assert "verification_command_ms" in inspect.signature(metrics_from_report).parameters
    from localforge.benchmarks.preflight import verify_native_prerequisite
    from localforge.conductor.feedback import FailureFeedback, compact_repair_items
    from localforge.conductor.runtime import (
        QUALIFIED_FASTAPI_RUNTIME_HASH,
        LocalRuntimeFactory,
    )
    from localforge.conductor.service import Conductor
    from localforge.conductor.token_limits import _patch_receipt
    from localforge.profiles import build_python_profile
    from localforge.tools import ToolRegistry
    from localforge.verification import Verifier
    from localforge.verification.excerpts import diagnostic_excerpt

    assert str(wheel) in localforge.__file__, 'inspection_used_editable_source'
    assert callable(verify_native_prerequisite)
    assert not operational_qualification(None, executor_sha256='a' * 64,
        settings_sha256='b' * 64)['passed']
    fixtures = {name: len(load_project(name).plan.tasks) for name in MANIFEST_HASHES}
    assert fixtures == {'expense_cli': 5, 'url_shortener': 10, 'job_service': 18}
    schema = ToolRegistry().worker_response_schema(allow_completion=False, source_hash='a' * 64)
    assert len(schema['anyOf']) == 7
    assert callable(Verifier.output_excerpt), 'wheel_missing_verified_check_feedback'
    assert inspect.signature(WorkerSession).parameters['max_repeated_no_progress_calls'].default == 3
    assert inspect.signature(LocalRuntimeFactory).parameters['enable_fastapi_runtime'].default is False
    assert QUALIFIED_FASTAPI_RUNTIME_HASH == 'd46798fee5699755a7b5c708254651827e3ce2f7b8502e4ab2f703e752affb58'
    assert callable(_patch_receipt), 'wheel_missing_bounded_patch_receipt'
    assert WORKER_PROMPT_VERSION == 'worker-v16' and len(worker_tool_guide(ToolRegistry()).encode()) < 1600
    from localforge.agents.prompts import REVIEWER_PROMPT_VERSION, worker_system_prompt
    assert REVIEWER_PROMPT_VERSION == 'reviewer-v3'
    assert len(worker_system_prompt(ToolRegistry()).encode()) == 2995
    from localforge.agents.reviewer import Reviewer
    reviewer_source = inspect.getsource(Reviewer.review)
    assert 'except PathSecurityError as exc:' in reviewer_source
    assert "raise ActionValidationError('review paths violate path policy') from exc" in reviewer_source
    assert inspect.signature(WorkerSession).parameters['required_check_ids'].default == ()
    from localforge.tools.contracts import ReadFileArguments
    assert ReadFileArguments.model_fields['byte_offset'].default == 0
    assert callable(WorkerSession._advance_inspection)
    assert inspect.signature(WorkerSession).parameters['required_read_paths'].default == ()
    assert inspect.signature(WorkerSession).parameters['required_import_creates'].default is None
    completion = ToolRegistry().worker_response_schema(allow_completion=True,
        source_hash='a' * 64, changed_paths=('src/example.py',),
        allowed_check_ids=('task.example',))['anyOf'][-1]
    assert completion['properties']['changed_paths']['const'] == ['src/example.py']
    requested = completion['properties']['requested_check_ids']
    assert requested['maxItems'] == 1 and requested['items']['enum'] == ['task.example']
    assert 'prior_input_manifest_hash' in FailureFeedback.model_fields
    assert callable(compact_repair_items), 'wheel_missing_compact_repair_context'
    assert Conductor._worker_check_ids(SimpleNamespace(profile=build_python_profile()),
        SimpleNamespace(validation_policy=SimpleNamespace(required_command_ids=('task.example',)))) == (
            'compileall', 'ruff', 'task.example')
    assert diagnostic_excerpt('F401 unused import\n' + 'footer\n' * 100, 40).startswith('F401')
    for module, flags in [('localforge', ['--help']), ('localforge.mcp.server', ['--help']),
                          ('localforge.benchmarks.harness', ['--help'])]:
        program = (f'import sys,runpy; sys.path.insert(0,{str(wheel)!r}); '
                   f'sys.argv={[module, *flags]!r}; runpy.run_module({module!r},run_name="__main__")')
        result = subprocess.run([sys.executable, '-I', '-c', program], capture_output=True, text=True, timeout=30, check=False)
        assert result.returncode == 0 and 'usage:' in result.stdout.lower(), f'{module}_help_failed'
        print(result.stdout.rstrip())
    print(json.dumps({'wheel': str(wheel), 'sha256': hashlib.sha256(wheel.read_bytes()).hexdigest(),
        'required_members': required, 'packaged_modules': len(modules),
        'source_and_snapshot_match': True, 'm46_review_path_contract': True,
        'fixtures': fixtures, 'tool_branches': len(schema['anyOf']),
        'production_dependencies': ['pydantic==2.13.5'], 'verified_check_feedback': True,
        'observation_loop_limit': 3, 'qualified_fastapi_opt_in': True,
        'bounded_patch_receipt': True, 'compact_worker_guide': True,
        'source_bound_repair_feedback': True, 'compact_repair_context': True,
        'bounded_approved_completion_checks': True,
        'trusted_optional_syntax_lint_checks': True, 'actionable_diagnostic_excerpts': True,
        'complete_durable_verification_timing': True, 'result': 'passed'}, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

