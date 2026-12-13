"""Explicit artifact and resource profiles; candidate selection stays gated."""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

from localforge.security import read_verified_regular_file


@dataclass(frozen=True)
class LocalModelProfile:
    alias: str
    repository: str
    revision: str
    filename: str
    sha256: str
    byte_length: int
    artifact_directory: str
    context: int
    input_tokens: int
    output_tokens: int
    gpu_layers: int
    thinking_budget: int | None = None
    constrained_thinking_budget: int = 0
    temperature: float = 0.0
    top_p: float | None = None
    top_k: int | None = None
    min_p: float | None = None
    presence_penalty: float | None = None
    repeat_penalty: float = 1.05
    seed: int | None = None

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True,
            separators=(',', ':')).encode()).hexdigest()


BASELINE_MODEL = LocalModelProfile(
    alias='Qwen2.5-Coder-7B-Instruct-Q4_K_M', repository='Qwen/Qwen2.5-Coder-7B-Instruct-GGUF',
    revision='13fb94bfda8c8cf22497dc57b78f391a9acb426a', filename='qwen2.5-coder-7b-instruct-q4_k_m.gguf',
    sha256='509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c',
    byte_length=4683073536, artifact_directory='build/m8-model', context=4096,
    input_tokens=2816, output_tokens=1024, gpu_layers=99,
)

CANDIDATE_MODEL = LocalModelProfile(
    alias='Qwen3.5-9B-Q4_K_M', repository='unsloth/Qwen3.5-9B-GGUF',
    revision='3885219b6810b007914f3a7950a8d1b469d598a5', filename='Qwen3.5-9B-Q4_K_M.gguf',
    sha256='03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8',
    byte_length=5680522464, artifact_directory='build/m39-model-candidate', context=8192,
    input_tokens=5888, output_tokens=2048, gpu_layers=23, thinking_budget=512,
    temperature=0.6,top_p=0.95,top_k=20,min_p=0.0,presence_penalty=0.0,repeat_penalty=1.0,seed=1729,
)


def model_profile(alias: str) -> LocalModelProfile:
    for profile in (BASELINE_MODEL, CANDIDATE_MODEL):
        if profile.alias == alias:
            return profile
    raise ValueError('local_model_profile_unknown')


def thinking_for_request(request) -> bool | None:
    """Only constrained worker bookkeeping can skip the candidate's reasoning."""
    if request.model != CANDIDATE_MODEL.alias:
        return None
    from localforge.models.protocol import ModelRole
    branches = request.response_schema.get('anyOf')
    if request.role is ModelRole.WORKER and isinstance(branches,list) and len(branches)==1:
        properties = branches[0].get('properties',{}) if isinstance(branches[0],dict) else {}
        def constant(name):
            value = properties.get(name,{}) if isinstance(properties,dict) else {}
            return value.get('const') if isinstance(value,dict) else None
        if constant('action')=='complete' or (
            constant('action')=='tool' and constant('name') in {'read_file','run_check'}
        ):
            return False
    return True


def require_model_qualification(assets: Path, profile: LocalModelProfile, binary_sha256: str) -> None:
    """Check raw successful repetitions, rather than trusting a promoted boolean."""
    if profile == BASELINE_MODEL:
        return
    from localforge.benchmarks.catalog import load_project, manifest_hash
    from localforge.benchmarks.harness import TrialRecord
    from localforge.benchmarks.operations import operational_qualification

    path = assets / 'build/model-qualifications' / (profile.sha256 + '.json')
    raw, _, _ = read_verified_regular_file(path, trusted_root=assets, max_bytes=1024*1024)
    record = json.loads(raw)
    if record['profile_sha256'] != profile.fingerprint or record['binary_sha256'] != binary_sha256:
        raise ValueError('local_model_qualification_identity_mismatch')
    artifacts = record['artifact_sha256']
    for name, digest in artifacts.items():
        read_verified_regular_file(assets/name, trusted_root=assets,
            max_bytes=8*1024*1024, expected_sha256=digest)
    counts = Counter()
    identities = set()
    tasks = 0
    for name in record['trial_records']:
        data, _, _ = read_verified_regular_file(assets/name, trusted_root=assets,
            max_bytes=64*1024, expected_sha256=artifacts[name])
        trial = TrialRecord.model_validate_json(data)
        spec = load_project(trial.benchmark_id)
        result = trial.result
        identity = (trial.benchmark_id, trial.repetition)
        if (identity in identities or trial.status != 'complete' or trial.execution != 'live'
            or trial.fixture_hash != manifest_hash(spec) or result is None or not result.acceptance_success
            or trial.configuration.workers != 1 or trial.configuration.slots != 1
            or trial.configuration.supervisor or not trial.configuration.reviewer
            or result.executor_sha256 != record['implementation_sha256']
            or result.settings_sha256 != record['settings_sha256']
            or result.minimum_free_vram_mib is None or result.minimum_free_vram_mib < 512
            or result.unavailable_measurements
            or result.canonical_count != len(spec.plan.tasks)
            or result.canonical_task_ids != spec.canonical_task_ids):
            raise ValueError('local_model_qualification_trial_invalid')
        identities.add(identity)
        counts[trial.benchmark_id] += 1
        tasks += result.canonical_count
    if tasks < 30 or any(counts[name] < 3 for name in ('expense_cli','url_shortener','job_service')):
        raise ValueError('local_model_qualification_reproducibility_incomplete')
    op = record['operational_qualification']
    if op not in artifacts or not operational_qualification(assets/op,
        executor_sha256=record['implementation_sha256'], settings_sha256=record['settings_sha256'],
        execution_backend='linux_docker')['passed']:
        raise ValueError('local_model_operational_qualification_invalid')
