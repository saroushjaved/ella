"""Load only hash-pinned packaged benchmarks, never client-supplied code."""

from __future__ import annotations

import hashlib
import json
from importlib.resources import files
from typing import Literal
from uuid import UUID

from pydantic import UUID4, Field, model_validator

from localforge.context.bundle import deterministic_uuid4
from localforge.domain._base import SchemaModel
from localforge.models.protocol import PlanAction
from localforge.profiles import PythonProfileConfig, TrustedCheck, build_python_profile
from localforge.security import path_is_within_scope, validate_path_set

# Hashes for the lint-clean protected contracts; edits require explicit re-freeze.
MANIFEST_HASHES = {
    'expense_cli': '8eac94ebdc9c4bd5354f8f6725d5779f654f2b1a1967bdb528b8070dffefbb91',
    'url_shortener': '79ddc11154999c9ca41a8f47ab4ea2627270bff38a57b80e543919e6ec9dd812',
    'job_service': '2daeb825ab64c9008a7345105d2ea577005a610c6a0579684bafcaf821333756',
}


class BenchmarkProject(SchemaModel):
    benchmark_id: Literal['expense_cli', 'url_shortener', 'job_service']
    objective: str = Field(min_length=1, max_length=4096)
    profile: Literal['python_cli', 'fastapi']
    required_imports: tuple[str, ...] = Field(max_length=8)
    initial_files: dict[str, str]
    plan: PlanAction
    canonical_task_ids: tuple[UUID4, ...]

    @model_validator(mode='after')
    def protected_contracts(self):
        validate_path_set(self.initial_files)
        if len(self.initial_files) > 100 or sum(len(value.encode()) for value in self.initial_files.values()) > 256 * 1024:
            raise ValueError('benchmark_seed_bounds')
        if len(self.canonical_task_ids) != len(self.plan.tasks) or len(set(self.canonical_task_ids)) != len(self.plan.tasks):
            raise ValueError('canonical_task_ids_mismatch')
        minimum, maximum = {'expense_cli': (4, 6), 'url_shortener': (8, 12), 'job_service': (15, 25)}[self.benchmark_id]
        if not minimum <= len(self.plan.tasks) <= maximum:
            raise ValueError('benchmark_task_count')
        for task in self.plan.tasks:
            validation = f'validation/test_{task.key}.py'
            if validation not in self.initial_files or task.required_check_ids != (f'task.{task.key}',):
                raise ValueError('missing_protected_task_contract')
            if any(path_is_within_scope(path, task.write_scope) for path in self.initial_files):
                raise ValueError('protected_contract_writable')
            expected = canonical_id(self.benchmark_id, task.key, self.initial_files[validation])
            if self.canonical_task_ids[self.plan.tasks.index(task)] != expected:
                raise ValueError('canonical_identity_changed')
        return self

    def check_profile(self):
        return build_python_profile(PythonProfileConfig(task_checks=tuple(TrustedCheck(
            command_id=f'task.{task.key}', category='task', executable='python',
            argv=('-m', 'pytest', '-q', f'validation/test_{task.key}.py'), timeout_seconds=120,
        ) for task in self.plan.tasks)))


def canonical_id(benchmark_id: str, key: str, contract: str) -> UUID:
    return deterministic_uuid4(f'localforge-benchmark-v1/{benchmark_id}/{key}/{hashlib.sha256(contract.encode()).hexdigest()}'.encode())


def load_project(name: str) -> BenchmarkProject:
    if name not in MANIFEST_HASHES:
        raise ValueError('unknown_benchmark')
    data = files('localforge.benchmarks').joinpath('projects', name + '.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != MANIFEST_HASHES[name]:
        raise ValueError('benchmark_manifest_changed')
    return BenchmarkProject.model_validate_json(data)


def manifest_hash(project: BenchmarkProject) -> str:
    return hashlib.sha256(json.dumps(project.model_dump(mode='json'), sort_keys=True,
        separators=(',', ':'), ensure_ascii=True).encode()).hexdigest()
