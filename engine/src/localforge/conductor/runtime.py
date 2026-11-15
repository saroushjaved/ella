"""Wire the qualified local model and protected Sandbox checks into M10."""

from __future__ import annotations

import asyncio
import hashlib
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from urllib.request import Request, urlopen
from uuid import UUID, uuid4

from localforge.agents.planner import Planner
from localforge.conductor.control import ControlError
from localforge.conductor.feedback import IntegrationCheckFailed
from localforge.conductor.recovery import RecoveryService
from localforge.conductor.recovery_records import write_record
from localforge.conductor.service import Conductor
from localforge.domain._base import SchemaModel
from localforge.domain.execution import VerificationStatus
from localforge.domain.project import ProjectProfile
from localforge.errors import LocalForgeError
from localforge.models.llama import (
    LlamaServerManager,
    LlamaServerProfile,
    ModelArtifactVerifier,
)
from localforge.models.protocol import ModelExchangeAudit
from localforge.observability.events import EventAppender, EventDraft
from localforge.profiles import build_python_profile
from localforge.repository.exchange import SnapshotEntry, build_snapshot_manifest
from localforge.repository.integration import VerificationAttestation
from localforge.repository.integration import VerificationStatus as TrialStatus
from localforge.repository.manager import RepositoryManager
from localforge.sandbox import WindowsSandbox
from localforge.security import read_verified_regular_file
from localforge.tools import ToolExecutor
from localforge.tools.workspace import scan_workspace, source_tree_hash
from localforge.verification import Verifier
from localforge.verification.engine import SandboxCheckDispatcher

QUALIFIED_RUNTIME_HASH = '612143e25609f9146ff3c2c66657877ecea19e4cad451624138aaa89ec377d09'
# API/isolation, resources and eight live tamper cases: logs/m11-fastapi-qualification.json.
QUALIFIED_FASTAPI_RUNTIME_HASH = 'd46798fee5699755a7b5c708254651827e3ce2f7b8502e4ab2f703e752affb58'
QUALIFIED_RUNNER_HASH = '534a8997a9d2b6668e6f397613108d190f29d54613ed03ea343d7d87c25cfcc4'
QUALIFIED_LLAMA_HASH = 'd6cac5d6ab1bb7369192cffb6bc48945a379227d7e6a95c8bb16fa6e91d6d514'


class LocalAuditRecord(SchemaModel):
    role: str
    exchanges: tuple[ModelExchangeAudit, ...]
    omitted_exchanges: int


class LocalRuntimeFactory:
    """One server and one decoding slot shared across all project runtimes."""

    def __init__(self, assets_root: Path, *, port: int = 8080,
                 enable_fastapi_runtime: bool = False, execution_backend: str = 'windows_sandbox',
                 settings=None, allow_unqualified_model_profile: bool = False) -> None:
        if type(enable_fastapi_runtime) is not bool:
            raise ValueError('FastAPI runtime selection must be boolean')
        self.assets_root = assets_root.resolve()
        self.enable_fastapi_runtime = enable_fastapi_runtime
        if execution_backend not in {'windows_sandbox', 'linux_docker'}:
            raise ValueError('unknown execution backend')
        self.execution_backend = execution_backend
        self.port = port
        from localforge.models.profiles import BASELINE_MODEL, model_profile
        if type(allow_unqualified_model_profile) is not bool:
            raise ValueError('model qualification opt-in must be boolean')
        self.allow_unqualified_model_profile = allow_unqualified_model_profile
        self.model_spec = model_profile(settings.worker.model) if settings is not None else BASELINE_MODEL
        self.server = None
        self._load_lock = asyncio.Lock()
        self._execution_lock = asyncio.Lock()

    def __call__(self, project, control):
        return ProjectRuntime(project, control, self)

    def environment_hash_for(self, profile):
        if self.execution_backend == 'linux_docker':
            import hashlib

            from localforge.linux_executor.contracts import (
                load_identity,
                require_qualification,
            )
            from localforge.serialization import canonical_json_bytes
            root = self.assets_root / 'build/linux-vm'
            identity = load_identity(root / 'runtime/identity.json')
            require_qualification(root, identity)
            encoded = canonical_json_bytes(identity)
            return source_tree_hash((SnapshotEntry(path='identity.json',
                sha256=hashlib.sha256(encoded).hexdigest(), byte_length=len(encoded)),))
        if profile == ProjectProfile.FASTAPI and self.enable_fastapi_runtime:
            return QUALIFIED_FASTAPI_RUNTIME_HASH
        return QUALIFIED_RUNTIME_HASH

    def environment_paths(self, profile, pinned_hash):
        if self.execution_backend == 'linux_docker':
            raise ControlError('linux_backend_requires_linux_verifier')
        if pinned_hash == QUALIFIED_RUNTIME_HASH:
            name = 'm6-runtime'
        elif (profile == ProjectProfile.FASTAPI and self.enable_fastapi_runtime
              and pinned_hash == QUALIFIED_FASTAPI_RUNTIME_HASH):
            name = 'm11-runtime-fastapi'
        else:
            raise ControlError('sandbox_environment_selection_invalid')
        return (self.assets_root / 'build' / name,
                self.assets_root / 'build' / (name + '-manifest.json'), pinned_hash)

    async def ready(self, state_root: Path) -> None:
        async with self._load_lock:
            if self.server is not None:
                return
            binary = self.assets_root / 'build/m8-llama-build/bin/llama-server.exe'
            data, _, digest = read_verified_regular_file(binary,
                trusted_root=self.assets_root, max_bytes=128 * 1024 * 1024)
            del data
            if digest != QUALIFIED_LLAMA_HASH:
                raise ControlError('local_model_binary_unqualified')
            from localforge.models.profiles import require_model_qualification
            if not self.allow_unqualified_model_profile:
                try:
                    await asyncio.to_thread(require_model_qualification,self.assets_root,self.model_spec,digest)
                except (OSError,ValueError,KeyError,LocalForgeError) as exc:
                    raise ControlError('local_model_profile_unqualified') from exc
            spec = self.model_spec
            artifact = await asyncio.to_thread(ModelArtifactVerifier(expected_sha256=spec.sha256,
                expected_bytes=spec.byte_length,revision=spec.revision).verify,
                self.assets_root / spec.artifact_directory / spec.filename)
            server = LlamaServerManager(binary=binary, model=artifact,
                state_root=state_root / 'model-server',
                cuda_bin=self.assets_root / 'build/m8-cuda-toolkit/bin',
                profile=LlamaServerProfile(slots=1,context_per_slot=spec.context,gpu_layers=spec.gpu_layers), port=self.port)
            await asyncio.to_thread(server.start, timeout_seconds=300)
            self.server = server

    async def close(self) -> None:
        if self.server:
            await asyncio.to_thread(self.server.stop)
            self.server = None

    async def count_input_tokens(self, messages, *, enable_thinking=None) -> int:
        """Use the pinned local tokenizer/template; this performs no inference."""
        if self.server is None or self.server.token is None:
            raise ControlError('local_model_unavailable')
        token = self.server.token

        def post(route, body):
            encoded = json.dumps(body, ensure_ascii=False, allow_nan=False).encode()
            request = Request(f'http://127.0.0.1:{self.port}/{route}', data=encoded,
                headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'},
                method='POST')
            with urlopen(request, timeout=10) as response:
                payload = response.read(2 * 1024 * 1024 + 1)
            if len(payload) > 2 * 1024 * 1024:
                raise ControlError('tokenizer_response_invalid')
            return json.loads(payload)

        body = {'messages': [{'role': message.role.value, 'content': message.content} for message in messages]}
        if enable_thinking is not None:
            if type(enable_thinking) is not bool:
                raise ControlError('tokenizer_mode_invalid')
            body['chat_template_kwargs'] = {'enable_thinking':enable_thinking}
        prompt = await asyncio.to_thread(post, 'apply-template',body)
        if not isinstance(prompt, dict) or not isinstance(prompt.get('prompt'), str):
            raise ControlError('tokenizer_response_invalid')
        tokens = await asyncio.to_thread(post, 'tokenize',
            {'content': prompt['prompt'], 'add_special': True, 'parse_special': True})
        if (not isinstance(tokens, dict) or not isinstance(tokens.get('tokens'), list)
            or any(type(item) is not int or item < 0 for item in tokens['tokens'])):
            raise ControlError('tokenizer_response_invalid')
        return len(tokens['tokens'])


class _RecordingProvider:
    def __init__(self, wrapped, runtime, task=None, attempt=None):
        self.wrapped, self.runtime = wrapped, runtime
        self.task, self.attempt = task, attempt
        self.provider, self.model = wrapped.provider, wrapped.model

    async def health(self):
        return await self.wrapped.health()

    async def complete(self, request, *, cancel):
        from localforge.conductor.token_limits import bound_local_request
        from localforge.models.profiles import thinking_for_request
        counter = self.runtime.shared.count_input_tokens
        if thinking_for_request(request) is False:
            async def counter(messages):
                return await self.runtime.shared.count_input_tokens(messages,enable_thinking=False)
        bounded = await bound_local_request(request,
            max_input_tokens=self.runtime.control.settings.context.worker_input_tokens,
            token_counter=counter, cancel=cancel)
        if bounded.omitted_history_hashes:
            self.runtime.event('local_history_compacted',
                {'omitted_history_hashes': list(bounded.omitted_history_hashes)},
                task=self.task, attempt=self.attempt)
        response = await self.wrapped.complete(bounded.request, cancel=cancel)
        usage = response.usage
        self.runtime.event('local_model_usage', {
            'role': request.role.value,
            'provider': usage.provider, 'model': usage.model,
            'input_tokens': usage.input_tokens, 'output_tokens': usage.output_tokens,
            'cached_tokens': usage.cached_tokens, 'cache_write_tokens': usage.cache_write_tokens,
            'latency_ms': usage.latency_ms, 'estimated_cost_usd': 0.0,
            'finish_reason': response.finish_reason.value,
        }, task=self.task, attempt=self.attempt)
        return response


class _RecordingVerifier:
    def __init__(self, wrapped, runtime):
        self.wrapped, self.runtime = wrapped, runtime

    def output_excerpt(self, artifact):
        return self.wrapped.output_excerpt(artifact)

    async def verify(self, **arguments):
        result = await self.wrapped.verify(**arguments)
        snapshot = arguments['snapshot']
        self.runtime.event('verification_completed', {
            'run_id': str(result.run_id), 'status': result.status.value,
            'commands': [{
                'command_id': command.command_id, 'status': command.status.value,
                'exit_code': command.exit_code, 'duration_ms': command.duration_ms,
                'stdout': {'relative_path': f'projects/{self.runtime.project_id.hex}/{command.stdout.relative_path}',
                    'content_hash': command.stdout.sha256}
                    if command.stdout else None,
                'stderr': {'relative_path': f'projects/{self.runtime.project_id.hex}/{command.stderr.relative_path}',
                    'content_hash': command.stderr.sha256}
                    if command.stderr else None,
            } for command in result.commands],
        }, task=self.runtime.control.store.get_task(snapshot.task_id),
           attempt=self.runtime.control.store.get_attempt(snapshot.attempt_id))
        return result


class _CheckDispatcher:
    def __init__(self, runtime):
        self.runtime = runtime

    async def dispatch(self, request):
        conductor = self.runtime.conductor
        dispatcher = SandboxCheckDispatcher(verifier=self.runtime.verifier,
            policy=self.runtime.profile, snapshot_resolver=self.runtime.check_snapshot,
            cancel=conductor._cancel)
        async with conductor._sandbox_slot:
            return await dispatcher.dispatch(request)


class _RecordingToolExecutor:
    def __init__(self, runtime):
        self.runtime = runtime
        self.delegate = ToolExecutor(check_dispatcher=_CheckDispatcher(runtime))
        self.registry = self.delegate.registry

    def open_session(self, **arguments):
        return self.delegate.open_session(**arguments)

    async def response_schema(self, session, *, allow_completion):
        return await self.delegate.response_schema(session, allow_completion=allow_completion)

    async def execute(self, request, session):
        attempt = self.runtime.control.store.get_attempt(session.attempt_id)
        task = self.runtime.control.store.get_task(attempt.task_id) if attempt else None
        self.runtime.event('worker_action', {'role': 'worker', 'status': 'running',
            'tool_name': request.name, 'tool_status': 'running'}, task=task, attempt=attempt)
        result = await self.delegate.execute(request, session)
        self.runtime.event('worker_action', {'role': 'worker', 'status': 'completed',
            'tool_name': request.name, 'tool_status': 'ok' if result.ok else 'error',
            'error_class': result.error_class},
            task=task, attempt=attempt)
        return result


class _RecordingSandbox:
    def __init__(self, prepared, runtime):
        self.prepared, self.runtime = prepared, runtime
        self.delegate = runtime.execution_backend(prepared)

    async def run(self, request, *, cancel):
        from localforge.conductor.recovery_records import (
            SandboxOwnershipRecord,
            read_record,
        )
        attempt = self.runtime.control.store.get_attempt(request.attempt_id)
        task = self.runtime.control.store.get_task(attempt.task_id) if attempt else None
        self.runtime.event('sandbox_requested', {'run_id': str(request.run_id)}, task=task, attempt=attempt)
        try:
            return await self.delegate.run(request, cancel=cancel)
        finally:
            kind = 'sandbox_state_unknown'
            ownership_path = self.prepared.run_root / 'ownership.json'
            if ownership_path.exists():
                record = read_record(ownership_path, 'sandbox_ownership', SandboxOwnershipRecord,
                                     state_root=self.runtime.state_root)
                if (record.run_id == request.run_id and record.state == 'stopped'
                    and record.session_id == request.session_id and record.attempt_id == request.attempt_id
                    and record.request_hash == request.request_hash):
                    kind = 'sandbox_stopped'
            self.runtime.event(kind, {'run_id': str(request.run_id),
                'cold_start_ms': getattr(self.delegate, 'cold_start_ms', None)}, task=task, attempt=attempt)


class ProjectRuntime:
    def __init__(self, project, control, shared: LocalRuntimeFactory) -> None:
        self.project_id, self.control, self.shared = project.id, control, shared
        # Each job has a fresh runtime session. After its children drain, a new
        # resume can safely interrupt attempts abandoned by the prior job.
        self.session_id = uuid4()
        self.state_root = control.root / 'projects' / project.id.hex
        self.state_root.mkdir(parents=True, exist_ok=True)
        self.manager = RepositoryManager(Path(project.repository_path), self.state_root)
        self.profile = getattr(control, 'profile', None) or build_python_profile()
        settings = control.settings
        spec = shared.model_spec
        from localforge.models.profiles import BASELINE_MODEL
        recorded_model = project.policy_snapshot.get('local_model_profile_sha256')
        if (recorded_model is None and spec != BASELINE_MODEL) or (
            recorded_model is not None and recorded_model != spec.fingerprint
        ):
            raise ControlError('project_model_profile_changed')
        if (settings.runtime.logical_workers not in {1, 2} or settings.runtime.inference_slots != 1
            or settings.runtime.sandbox_slots != 1):
            raise ControlError('runtime_slots_unqualified')
        for endpoint in (settings.worker, settings.reviewer):
            if (endpoint.provider != 'openai_compatible' or endpoint.model != spec.alias
                or str(endpoint.base_url).rstrip('/') != f'http://127.0.0.1:{shared.port}/v1'):
                raise ControlError('local_provider_configuration_unsupported')
        if (settings.context.request_context_tokens != spec.context
            or settings.context.worker_input_tokens > spec.input_tokens
            or settings.context.max_output_tokens > spec.output_tokens
            or settings.context.worker_input_tokens + settings.context.max_output_tokens
                + settings.context.safety_margin_tokens > spec.context):
            raise ControlError('local_context_configuration_unqualified')
        if project.policy_snapshot.get('python_policy_hash') != self.profile.policy_hash:
            raise ControlError('verification_policy_changed')
        if not control.settings.sandbox.required or control.settings.sandbox.network_enabled:
            raise ControlError('sandbox_policy_invalid')
        # Loading manifests never launches a model or a guest. Billing/repository
        # recovery fences therefore precede all inference and verification.
        if settings.sandbox.backend != shared.execution_backend:
            raise ControlError('execution_backend_configuration_mismatch')
        if shared.execution_backend == 'linux_docker':
            from localforge.linux_executor.verifier import LinuxVerifier
            self.environment_hash = shared.environment_hash_for(project.profile)
            if project.policy_snapshot.get('sandbox_runtime_hash') != self.environment_hash:
                raise ControlError('linux_project_environment_changed')
            verifier = LinuxVerifier(state_root=self.state_root, assets_root=shared.assets_root,
                backend_factory=lambda prepared: _RecordingSandbox(prepared, self))
            self.linux_identity, self.linux_connection = verifier.identity, verifier.connection
        else:
            runtime_root, manifest_path, self.environment_hash = shared.environment_paths(
                project.profile, project.policy_snapshot.get('sandbox_runtime_hash', QUALIFIED_RUNTIME_HASH))
            manifest_bytes, _, _ = read_verified_regular_file(
                manifest_path, trusted_root=shared.assets_root, max_bytes=8 * 1024 * 1024)
            manifest = json.loads(manifest_bytes)
            entries = tuple(SnapshotEntry.model_validate_json(json.dumps(entry)) for entry in manifest['entries'])
            if source_tree_hash(entries) != self.environment_hash or manifest['runtime_hash'] != self.environment_hash:
                raise ControlError('sandbox_runtime_unqualified')
            verifier = Verifier(state_root=self.state_root,
                runtime_root=runtime_root, environment_entries=entries,
                runner_path=shared.assets_root / 'build/guest-runner/LocalForge.GuestRunner.exe',
                expected_runner_sha256=QUALIFIED_RUNNER_HASH,
                backend_factory=lambda prepared: _RecordingSandbox(prepared, self))
        self.verifier = _RecordingVerifier(verifier, self)
        self.conductor = Conductor(store=control.store, manager=self.manager,
            verifier=self.verifier, profile=self.profile,
            provider_factory=self.provider,
            reviewer_factory=self.provider if getattr(control, 'reviewer_enabled', True) else None,
            trial_verifier=self.trial_verify, tool_executor=_RecordingToolExecutor(self),
            state_root=self.state_root, session_id=self.session_id,
            logical_workers=control.settings.runtime.logical_workers,
            context_input_limit=control.settings.context.worker_input_tokens,
            max_output_tokens=control.settings.context.max_output_tokens,
            model_temperature=spec.temperature,
            context_token_counter=self.context_tokens,
            review_token_counter=self.review_context_tokens,
            allow_guided_repairs=(settings.supervisor.automatic
                and settings.supervisor.max_guided_repairs_per_task == 1
                and project.supervisor_policy.enabled and project.supervisor_policy.automatic
                and project.supervisor_policy.max_guided_repairs_per_task == 1),
            audit_sink=self.record_audits, timing_sink=self.record_timing)

    async def context_tokens(self, payload):
        return await self._context_tokens(payload, for_review=False)

    async def review_context_tokens(self, payload):
        return await self._context_tokens(payload, for_review=True)

    async def _context_tokens(self, payload, *, for_review):
        if self.shared.server is None:
            return len(payload)  # Preserve conservative offline/test admission.
        from localforge.agents.prompts import (
            reviewer_system_prompt,
            worker_system_prompt,
        )
        from localforge.models.protocol import MessageRole, ModelMessage
        from localforge.tools import ToolRegistry
        self.conductor._cancel.raise_if_cancelled()
        count = await self.shared.count_input_tokens((
            ModelMessage(role=MessageRole.SYSTEM, content=(reviewer_system_prompt() if for_review
                else worker_system_prompt(ToolRegistry()))),
            ModelMessage(role=MessageRole.USER,
                content=('LOCALFORGE SOURCE-BOUND REVIEW CONTEXT DATA\n' if for_review
                    else 'LOCALFORGE SOURCE-BOUND CONTEXT DATA\n') + payload.decode('utf-8'))))
        self.conductor._cancel.raise_if_cancelled()
        # Reserve bounded room inside the same input cap: reviewer evidence or
        # the worker's next 1 KiB inspection result and exchange envelope.
        return count + (160 if for_review else 512)

    def record_timing(self, measurement, value, *, task, attempt):
        self.event('runtime_timing', {'measurement': measurement, 'duration_ms': value}, task=task, attempt=attempt)

    def record_audits(self, role, exchanges, *, task, attempt):
        from localforge.models.protocol import FinishReason
        malformed = sum(item.response is not None and item.action is None
            and item.error_class == 'ActionValidationError' and item.response.finish_reason is not FinishReason.LENGTH
            for item in exchanges)
        truncated = sum(item.response is not None and item.response.finish_reason is FinishReason.LENGTH
                        for item in exchanges)
        responses = sum(item.response is not None for item in exchanges)
        if exchanges:
            value = LocalAuditRecord(role=role, exchanges=tuple(exchanges[-4:]),
                                    omitted_exchanges=max(0, len(exchanges) - 4))
            path = self.state_root / 'model-audits' / f'{role}-{attempt.id.hex}.json'
            write_record(path, 'local_model_audit', value, state_root=self.state_root)
        self.event('model_exchange_summary', {'role': role, 'responses': responses,
            'malformed': malformed, 'truncated': truncated, 'exchanges': len(exchanges)}, task=task, attempt=attempt)

    def event(self, kind, payload, *, task=None, attempt=None):
        project = self.control.store.get_project(self.project_id)
        EventAppender(self.control.store.database).append(EventDraft(event_id=uuid4(),
            project_id=project.id, entity_type='project', entity_id=project.id,
            task_id=task.id if task else None, attempt_id=attempt.id if attempt else None,
            event_type=kind, entity_version=project.version,
            occurred_at=datetime.now(UTC), payload=payload, redacted=True))

    async def recover(self, project):
        return await RecoveryService(store=self.control.store, manager=self.manager,
            state_root=self.state_root, session_id=self.session_id,
            owner=self.control.owner, trial_verifier=self.trial_verify,
            sandbox_stop=self.stop_recovered_execution).recover(project.id)

    def execution_backend(self, prepared):
        if self.shared.execution_backend == 'linux_docker':
            from localforge.linux_executor.backend import LinuxDockerSandbox
            return LinuxDockerSandbox(prepared=prepared, identity=self.linux_identity,
                connection=self.linux_connection)
        if (prepared.run_root / 'backend.json').exists():
            raise ControlError('linux_recovery_requires_linux_backend')
        return WindowsSandbox(prepared=prepared)

    def stop_recovered_execution(self, prepared):
        if not (prepared.run_root / 'backend.json').exists():
            return WindowsSandbox(prepared=prepared).stop_recovered_owned()
        if self.shared.execution_backend != 'linux_docker':
            raise ControlError('linux_recovery_requires_linux_backend')
        return self.execution_backend(prepared).stop_recovered_owned()

    async def ready(self):
        await self.shared.ready(self.control.root)

    def provider(self, task=None, attempt=None):
        if self.shared.server is None:
            raise ControlError('local_model_unavailable')
        return _RecordingProvider(self.shared.server.provider(), self, task, attempt)

    async def plan(self, project):
        await self.ready()
        # Admission checks the immutable operator worktree before any planner call.
        self.manager.admit(create_repo=False, integration_ref=project.integration_ref,
            expected_initial_sha=project.initial_sha, expected_integration_tip=project.integration_tip)
        async with self.shared._execution_lock:
            planner = Planner(provider=self.provider(), operation_id=uuid4(),
                source_hash=hashlib.sha256(project.integration_tip.encode()).hexdigest(),
                provider_name=self.provider().provider, model=self.provider().model,
                allowed_check_ids=self.profile.command_ids,
                max_input_tokens=self.control.settings.context.worker_input_tokens,
                max_output_tokens=self.control.settings.context.max_output_tokens,
                temperature=self.shared.model_spec.temperature)
            outcome = await planner.plan(objective=project.objective,
                repository_summary={'initial_sha': project.initial_sha,
                    'profile': project.profile.value, 'integration_tip': project.integration_tip},
                cancel=self.conductor._cancel)
            return outcome.proposal

    def _snapshot(self, project, *, source_sha, task_id, attempt_id):
        workspace = self.manager.create_attempt_workspace(operation_id=uuid4(),
            project_id=project.id, task_id=task_id, attempt_id=uuid4(), base_sha=source_sha)
        source = self.manager.export_snapshot(workspace)
        # Snapshot identity must bind the verification to the original task/attempt.
        from localforge.repository.exchange import build_snapshot_manifest
        return build_snapshot_manifest(operation_id=uuid4(), project_id=project.id,
            task_id=task_id, attempt_id=attempt_id, source_revision=source_sha,
            root_path=Path(source.root_path), entries=source.entries, created_at=datetime.now(UTC))

    def check_snapshot(self, request):
        attempt = self.control.store.get_attempt(request.attempt_id)
        task = self.control.store.get_task(attempt.task_id) if attempt else None
        if (attempt is None or task is None or task.project_id != self.project_id
            or request.session_id != self.session_id or attempt.session_id != self.session_id
            or task.active_attempt_id != attempt.id):
            raise ControlError('check_identity_invalid')
        mutable = self.state_root / 'worker-inputs' / attempt.id.hex
        root = self.state_root / 'check-inputs' / uuid4().hex
        root.parent.mkdir(exist_ok=True)
        shutil.copytree(mutable, root)
        tree = scan_workspace(root, allow_worktree_git_pointer=False)
        entries = tuple(SnapshotEntry(path=item.path, sha256=item.sha256,
            byte_length=item.byte_length, mode=item.mode) for item in tree.files)
        return build_snapshot_manifest(operation_id=request.operation_id, project_id=self.project_id,
            task_id=task.id, attempt_id=attempt.id, source_revision=attempt.base_sha,
            root_path=root, entries=entries, created_at=datetime.now(UTC))

    def trial_verify(self, trial):
        if trial.project_id != self.project_id:
            raise ControlError('trial_identity_invalid')
        project = self.control.store.get_project(self.project_id)
        # Future benchmark contracts cannot run before their tasks exist.
        # Recheck the candidate and every already integrated task's protected
        # contract, along with the normal project checks, at this exact trial.
        task_rows = self.control.store.database.fetch_all('''SELECT id FROM tasks
            WHERE project_id=? AND (status='integrated' OR id=?)''',
            (str(project.id), str(trial.task_id)))
        command_ids = {'compileall', 'pytest', 'ruff'}
        for row in task_rows:
            command_ids.update(self.control.store.get_task(UUID(row['id'])).validation_policy.required_command_ids)
        snapshot = self._snapshot(project, source_sha=trial.trial_sha,
                                  task_id=trial.task_id, attempt_id=trial.attempt_id)
        result = asyncio.run(self.verifier.verify(snapshot=snapshot,
            session_id=self.session_id, policy=self.profile,
            command_ids=tuple(sorted(command_ids)), cancel=self.conductor._cancel))
        if (result.attempt_id != trial.attempt_id or result.source_tree_sha != trial.tree_sha
            or result.policy_hash != self.profile.policy_hash
            or result.environment_image_hash != self.environment_hash):
            raise ControlError('trial_verification_binding_invalid')
        if result.status is not VerificationStatus.PASS:
            raise IntegrationCheckFailed(self.conductor._verification_feedback(result, snapshot))
        return VerificationAttestation(verification_id=result.run_id,
            integration_id=trial.integration_id, attempt_id=trial.attempt_id,
            trial_sha=trial.trial_sha, tree_sha=trial.tree_sha,
            status=TrialStatus.PASSED if result.status is VerificationStatus.PASS else TrialStatus.FAILED,
            policy_hash=result.policy_hash, environment_hash=result.environment_image_hash,
            verified_at=result.finished_at)

    async def final_verify(self, project):
        if self.manager.read_ref(project.integration_ref) != project.integration_tip:
            raise ControlError('repository_diverged')
        rows = self.control.store.database.fetch_all('''SELECT id FROM tasks
            WHERE project_id=? ORDER BY id''', (str(project.id),))
        if not rows:
            return False
        task = self.control.store.get_task(UUID(rows[0]['id']))
        attempt_row = self.control.store.database.fetch_one('''SELECT id FROM attempts
            WHERE task_id=? AND status='passed' ORDER BY ordinal DESC LIMIT 1''', (str(task.id),))
        if attempt_row is None:
            raise ControlError('final_verification_evidence_missing')
        snapshot = await asyncio.to_thread(self._snapshot, project,
            source_sha=project.integration_tip, task_id=task.id, attempt_id=UUID(attempt_row['id']))
        from localforge.sandbox.staging import git_tree_sha
        expected_tree = await asyncio.to_thread(git_tree_sha, Path(snapshot.root_path), snapshot.entries,
                                               oid_hex_length=len(project.integration_tip))
        result = await self.verifier.verify(snapshot=snapshot,
            session_id=self.session_id, policy=self.profile,
            command_ids=self.profile.command_ids, cancel=self.conductor._cancel)
        if self.manager.read_ref(project.integration_ref) != project.integration_tip:
            raise ControlError('repository_diverged')
        if (result.attempt_id != UUID(attempt_row['id']) or result.source_tree_sha != expected_tree
            or result.policy_hash != self.profile.policy_hash
            or result.environment_image_hash != self.environment_hash):
            raise ControlError('final_verification_binding_invalid')
        return result.status is VerificationStatus.PASS

    async def escalate(self, project, tasks):
        from localforge.conductor.escalation import ExceptionalEscalation
        repository = self.manager.require_admitted()
        tree = self.manager.plumbing(repository,
            ['rev-parse', '--verify', f'{project.integration_tip}^{{tree}}']).stdout.decode('ascii').strip()
        return await ExceptionalEscalation(store=self.control.store, state_root=self.state_root,
            settings=self.control.settings, manager=self.manager).review_blocked(project, tasks,
                cancel=self.conductor._cancel, source_tree_sha=tree)
