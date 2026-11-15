"""Bounded one-action-at-a-time worker loop over the M4 tool broker."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from copy import deepcopy
from typing import Protocol
from uuid import UUID, uuid4

from pydantic import Field

from localforge.agents.prompts import (
    WORKER_PROMPT_VERSION,
    append_tool_exchange,
    estimate_request_tokens,
    worker_messages,
)
from localforge.context import bundle_hash_is_valid
from localforge.domain._base import SchemaModel, Sha256
from localforge.domain.execution import ContextBundle
from localforge.errors import (
    ActionValidationError,
    InferenceCancelledError,
    ProviderHealthError,
    ProviderProtocolError,
    ProviderTimeoutError,
    SandboxUnavailableError,
    WorkerLimitError,
    WorkerOutputLimitError,
)
from localforge.models.protocol import (
    AuditOutcome,
    CancellationToken,
    CompletionAction,
    FinishReason,
    InferenceProvider,
    ModelExchangeAudit,
    ModelRequest,
    ModelResponse,
    ModelRole,
    ProviderHealthStatus,
    ToolAction,
    await_with_cancel,
    model_hash,
    parse_worker_action,
)
from localforge.security.paths import (
    path_is_within_scope,
    validate_relative_path,
)
from localforge.tools import ToolRegistry, ToolRequest, ToolResult, ToolSession


class ToolBroker(Protocol):
    registry: ToolRegistry

    async def execute(self, request: ToolRequest, session: ToolSession) -> ToolResult: ...


class WorkerResult(SchemaModel):
    completion: CompletionAction
    final_source_hash: Sha256
    turns: tuple[ModelExchangeAudit, ...] = Field(min_length=1, max_length=256)


class WorkerSession:
    """Run an untrusted local model through the typed broker only."""

    def __init__(
        self,
        *,
        provider: InferenceProvider,
        broker: ToolBroker,
        tool_session: ToolSession,
        context: ContextBundle,
        provider_name: str,
        model: str,
        max_input_tokens: int,
        max_output_tokens: int = 1024,
        temperature: float = 0.0,
        max_turns: int = 32,
        max_repeated_tool_errors: int = 3,
        max_repeated_no_progress_calls: int = 3,
        required_tool_names: tuple[str, ...] = (),
        required_check_ids: tuple[str, ...] = (),
        finish_check_ids: tuple[str, ...] = (),
        required_read_paths: tuple[str, ...] = (),
        required_import_creates: Mapping[str, frozenset[str]] | None = None,
        request_timeout_seconds: float = 300.0,
        prompt_version: str = WORKER_PROMPT_VERSION,
        uuid_factory: Callable[[], UUID] = uuid4,
    ) -> None:
        if not 1 <= max_input_tokens <= 1_000_000:
            raise ValueError("max_input_tokens is outside policy")
        if not 1 <= max_output_tokens <= 100_000:
            raise ValueError("max_output_tokens is outside policy")
        if not 1 <= max_turns <= 256:
            raise ValueError("max_turns must be between 1 and 256")
        if type(max_repeated_tool_errors) is not int or not 1 <= max_repeated_tool_errors <= 256:
            raise ValueError('max_repeated_tool_errors must be between 1 and 256')
        if type(max_repeated_no_progress_calls) is not int or not 1 <= max_repeated_no_progress_calls <= 256:
            raise ValueError('max_repeated_no_progress_calls must be between 1 and 256')
        if not 0 < request_timeout_seconds <= 3600:
            raise ValueError("request timeout is outside policy")
        if not bundle_hash_is_valid(context):
            raise ValueError("worker context bundle hash is invalid")
        if context.source_revision != tool_session.source_revision:
            raise ValueError("worker context revision does not match the tool session")
        if context.estimated_tokens > max_input_tokens:
            raise WorkerLimitError("context bundle exceeds the worker input limit")
        self.provider = provider
        self.broker = broker
        self.tool_session = tool_session
        self.context = context
        self.provider_name = provider_name
        self.model = model
        self.max_input_tokens = max_input_tokens
        self.max_output_tokens = max_output_tokens
        from localforge.models.protocol import sampling_temperature
        self.temperature = sampling_temperature(temperature)
        self.max_turns = max_turns
        self.max_repeated_tool_errors = max_repeated_tool_errors
        self.max_repeated_no_progress_calls = max_repeated_no_progress_calls
        self.required_tool_names = frozenset(required_tool_names)
        self.required_check_ids = frozenset(required_check_ids)
        self.finish_check_ids = frozenset(finish_check_ids)
        if not self.finish_check_ids.issubset(tool_session.allowed_check_ids):
            raise ValueError('finish check is not approved for this session')
        if not self.required_check_ids.issubset(tool_session.allowed_check_ids):
            raise ValueError('required finish check is not approved for this session')
        if len(required_read_paths) > 64:
            raise ValueError('too many required inspection paths')
        self.required_read_paths = frozenset(validate_relative_path(path) for path in required_read_paths)
        known_paths = {entry.path for entry in tool_session.baseline_manifest.entries}
        if not self.required_read_paths.issubset(known_paths):
            raise ValueError('required inspection path is absent from the source manifest')
        imports = required_import_creates or {}
        if not set(imports).issubset(self.required_read_paths):
            raise ValueError('required import evidence must belong to an inspection path')
        for paths in imports.values():
            if any(not path_is_within_scope(path, tool_session.write_scope)
                   for path in paths):
                raise ValueError('required import create is outside the writable source')
        self.required_import_creates = {path: frozenset(paths) for path, paths in imports.items()}
        self.request_timeout_seconds = request_timeout_seconds
        self.prompt_version = prompt_version
        self.uuid_factory = uuid_factory
        self._audits: list[ModelExchangeAudit] = []

    @property
    def audit_records(self) -> tuple[ModelExchangeAudit, ...]:
        return tuple(self._audits)

    async def run(self, *, cancel: CancellationToken) -> WorkerResult:
        if self._audits:
            raise RuntimeError("a WorkerSession instance can run only once")
        await self._require_health(cancel)
        messages = worker_messages(self.context, self.broker.registry)
        completed_tools: set[str] = set()
        requested_check_ids: set[str] = set()
        passing_checks: dict[str, str] = {}
        failed_checks: dict[str, str] = {}
        pending_reads = {path: 0 for path in self.required_read_paths}
        pending_import_creates: set[str] = set()
        required_import_paths = set().union(*self.required_import_creates.values())
        present_import_paths = required_import_paths.intersection(
            entry.path for entry in self.tool_session.baseline_manifest.entries)
        failed_tools: dict[tuple[str, str, str, str], int] = {}
        observation_calls: dict[tuple[str, str, str], int] = {}

        for turn in range(1, self.max_turns + 1):
            cancel.raise_if_cancelled()
            # Task-check failures retain the ordinary conductor verification/
            # retry path. A known failed profile-only finish check must not
            # reopen completion when it releases the forced-finish phase.
            completion_admissible = not any(
                failed_checks.get(check) == self.tool_session.current_source_hash
                for check in self.finish_check_ids - self.required_check_ids)
            current_schema = await await_with_cancel(self.broker.response_schema(self.tool_session,
                allow_completion=(self.required_tool_names.issubset(completed_tools)
                                  and completion_admissible)),
                cancel=cancel, timeout_seconds=30.0)
            if pending_reads:
                current_schema = self._inspection_schema(current_schema, pending_reads)
            elif pending_import_creates:
                current_schema = self._missing_import_schema(current_schema, pending_import_creates)
            current_schema = self._completion_check_schema(current_schema, requested_check_ids)
            if failed_checks or self.context.previous_attempt_items:
                # Brief diagnosis precedes patch arguments in generation. This
                # metadata grants no authority and is never sent to the broker.
                current_schema = deepcopy(current_schema)
                for branch in current_schema['anyOf']:
                    if branch.get('properties', {}).get('name', {}).get('const') == 'apply_patch':
                        branch['properties']['reasoning'] = {
                            'type': 'string', 'minLength': 1, 'maxLength': 512}
                        branch['required'] = [*branch.get('required', ()), 'reasoning']
            finish_ready = (bool(self.required_check_ids) and not pending_reads
                and not pending_import_creates and self.required_tool_names.issubset(completed_tools)
                and all(passing_checks.get(check) == self.tool_session.current_source_hash
                        for check in self.required_check_ids | (requested_check_ids - self.finish_check_ids)))
            finish_check = None
            if finish_ready:
                pending_checks = sorted(check for check in self.finish_check_ids
                    if passing_checks.get(check) != self.tool_session.current_source_hash)
                if any(failed_checks.get(check) == self.tool_session.current_source_hash
                       for check in pending_checks):
                    finish_ready = False
                elif pending_checks:
                    finish_check = pending_checks[0]
                    branch = deepcopy(next(branch for branch in current_schema['anyOf']
                        if branch.get('properties', {}).get('name', {}).get('const') == 'run_check'))
                    branch['properties']['arguments']['properties']['command_id']['const'] = finish_check
                    current_schema = {**current_schema, 'anyOf': [branch]}
                    finish_ready = False
            if finish_ready:
                completion = next((branch for branch in current_schema['anyOf']
                    if branch.get('properties', {}).get('action', {}).get('const') == 'complete'), None)
                if completion is None:
                    raise ActionValidationError('verified worker finish has no completion schema')
                current_schema = {**current_schema, 'anyOf': [completion]}
            estimated = estimate_request_tokens(messages, current_schema)
            if estimated > self.max_input_tokens:
                raise WorkerLimitError("worker request history exceeds the input limit")
            request = ModelRequest(
                call_id=self._new_uuid4(),
                operation_id=self.tool_session.operation_id,
                session_id=self.tool_session.session_id,
                attempt_id=self.tool_session.attempt_id,
                role=ModelRole.WORKER,
                provider=self.provider_name,
                model=self.model,
                source_hash=self.tool_session.current_source_hash,
                context_hash=self.context.bundle_hash,
                prompt_version=self.prompt_version,
                messages=messages,
                response_schema=current_schema,
                estimated_input_tokens=estimated,
                max_input_tokens=self.max_input_tokens,
                max_output_tokens=self.max_output_tokens,
                temperature=self.temperature,
                timeout_seconds=self.request_timeout_seconds,
            )
            try:
                response = await await_with_cancel(
                    self.provider.complete(request, cancel=cancel),
                    cancel=cancel,
                    timeout_seconds=self.request_timeout_seconds,
                )
            except Exception as exc:
                self._audit_failure(turn, request, exc)
                raise

            action = None
            try:
                self._validate_response(request, response)
                if response.finish_reason is FinishReason.LENGTH:
                    raise WorkerOutputLimitError("model output was truncated by its output limit")
                action = parse_worker_action(response.content)
                if finish_check is not None and not (
                    isinstance(action, ToolAction) and action.name == 'run_check'
                    and action.arguments.get('command_id') == finish_check
                ):
                    raise ActionValidationError('worker must run the pending finish check')
                if finish_ready and not isinstance(action, CompletionAction):
                    raise ActionValidationError('worker must declare completion after current-source checks pass')
                if isinstance(action, CompletionAction) and not completion_admissible:
                    raise ActionValidationError('worker must pass current-source finish checks before completion')
                if pending_reads and not (
                    isinstance(action, ToolAction) and action.name == 'read_file'
                    and action.arguments.get('path') in pending_reads
                    and type(action.arguments.get('max_bytes')) is int
                    and action.arguments['max_bytes'] == 1024
                    and action.arguments.get('start_line', 1) == 1
                    and action.arguments.get('end_line') is None
                    and type(action.arguments.get('byte_offset', 0)) is int
                    and action.arguments.get('byte_offset', 0) == pending_reads[action.arguments['path']]
                ):
                    raise ActionValidationError('worker must inspect required source before other actions')
                if not pending_reads and pending_import_creates and not self._is_missing_import_create(
                    action, pending_import_creates,
                ):
                    raise ActionValidationError('worker must create missing imported source before other actions')
                if isinstance(action, CompletionAction) and not self.required_tool_names.issubset(completed_tools):
                    raise ActionValidationError("worker completed before required tool actions")
                if isinstance(action, CompletionAction):
                    if not set(action.requested_check_ids).issubset(self.tool_session.allowed_check_ids):
                        raise ActionValidationError('worker completion requested an unapproved check')
                    if set(action.requested_check_ids) != requested_check_ids:
                        raise ActionValidationError('worker completion check declaration differs from requested checks')
                    completion_schema = next((branch for branch in current_schema['anyOf']
                        if branch.get('properties', {}).get('action', {}).get('const') == 'complete'), None)
                    expected_paths = (completion_schema.get('properties', {})
                        .get('changed_paths', {}).get('const') if completion_schema else None)
                    if expected_paths is not None and set(action.changed_paths) != set(expected_paths):
                        raise ActionValidationError('worker changed-path declaration differs from verified source')
            except Exception as exc:
                self._audit_failure(turn, request, exc, response=response, action=action)
                raise

            if isinstance(action, CompletionAction):
                self._audits.append(
                    self._audit_accepted(turn, request, response, action)
                )
                return WorkerResult(
                    completion=action,
                    final_source_hash=self.tool_session.current_source_hash,
                    turns=tuple(self._audits),
                )

            assert isinstance(action, ToolAction)
            tool_request = ToolRequest(
                call_id=self._new_uuid4(),
                operation_id=self.tool_session.operation_id,
                session_id=self.tool_session.session_id,
                attempt_id=self.tool_session.attempt_id,
                source_hash=self.tool_session.current_source_hash,
                name=action.name,
                arguments=action.arguments,
            )
            try:
                tool_result = await await_with_cancel(
                    self.broker.execute(tool_request, self.tool_session),
                    cancel=cancel,
                    timeout_seconds=self.request_timeout_seconds,
                )
            except Exception as exc:
                self._audit_failure(
                    turn,
                    request,
                    exc,
                    response=response,
                    action=action,
                )
                raise
            self._audits.append(
                self._audit_accepted(
                    turn,
                    request,
                    response,
                    action,
                    tool_request=tool_request,
                    tool_result=tool_result,
                )
            )
            if tool_result.error_class == 'sandbox_unavailable':
                raise SandboxUnavailableError('isolated worker check unavailable')
            if tool_result.ok:
                if action.name == 'run_check':
                    # Dispatch success records a request, not a passing result
                    # or proof that the final source passed any required check.
                    requested_check_ids.add(action.arguments['command_id'])
                    value = tool_result.value
                    command_id = action.arguments['command_id']
                    if (not tool_result.truncated and isinstance(value, dict)
                        and value.get('command_id') == command_id and value.get('status') == 'pass'
                        and type(value.get('exit_code')) is int and value['exit_code'] == 0
                        and tool_request.source_hash == self.tool_session.current_source_hash):
                        passing_checks[command_id] = tool_request.source_hash
                        failed_checks.pop(command_id, None)
                    else:
                        passing_checks.pop(command_id, None)
                        failed_checks[command_id] = tool_request.source_hash
                if action.name == 'read_file':
                    path = action.arguments['path']
                    if path in pending_reads:
                        self._advance_inspection(pending_reads, path, tool_result)
                    if path not in pending_reads:
                        pending_import_creates.update(
                            set(self.required_import_creates.get(path, ())) - present_import_paths)
                elif action.name == 'apply_patch' and isinstance(tool_result.value, dict):
                    # Only successful broker receipts change presence. A rejected
                    # no-op or self-import patch cannot clear the creation gate.
                    created = set(tool_result.value.get('created_paths', ()))
                    deleted = set(tool_result.value.get('deleted_paths', ()))
                    present_import_paths.difference_update(deleted)
                    present_import_paths.update(created & required_import_paths)
                    pending_import_creates.difference_update(created)
                    pending_import_creates.update(deleted & required_import_paths)
                completed_tools.add(action.name)
                if action.name != 'apply_patch':
                    arguments_hash = hashlib.sha256(json.dumps(action.arguments, sort_keys=True,
                        separators=(',', ':'), allow_nan=False).encode()).hexdigest()
                    fingerprint = (action.name, arguments_hash, self.tool_session.current_source_hash)
                    observation_calls[fingerprint] = observation_calls.get(fingerprint, 0) + 1
                    if observation_calls[fingerprint] >= self.max_repeated_no_progress_calls:
                        raise WorkerLimitError('worker repeated an identical observation without source progress',
                                               reason='repeated_observation')
            else:
                if action.name == 'run_check' and isinstance(action.arguments.get('command_id'), str):
                    command_id = action.arguments['command_id']
                    passing_checks.pop(command_id, None)
                    failed_checks[command_id] = tool_request.source_hash
                arguments_hash = hashlib.sha256(json.dumps(action.arguments, sort_keys=True,
                    separators=(',', ':'), allow_nan=False).encode()).hexdigest()
                fingerprint = (action.name, tool_result.error_class, arguments_hash,
                               self.tool_session.current_source_hash)
                failed_tools[fingerprint] = failed_tools.get(fingerprint, 0) + 1
                if failed_tools[fingerprint] >= self.max_repeated_tool_errors:
                    raise WorkerLimitError('worker repeated an identical failed tool without source progress',
                                           reason='repeated_failed_tool')
            messages = append_tool_exchange(
                messages,
                model_output=response.content,
                result=tool_result,
                source_hash=self.tool_session.current_source_hash,
            )

        raise WorkerLimitError("worker exhausted its turn limit without completion")

    @staticmethod
    def _completion_check_schema(schema, requested_check_ids):
        """Generate one unique canonical list from actual broker dispatches."""
        if not any(branch.get('properties', {}).get('action', {}).get('const') == 'complete'
                   for branch in schema['anyOf']):
            return schema
        bound = deepcopy(schema)
        completion = next(branch for branch in bound['anyOf']
            if branch.get('properties', {}).get('action', {}).get('const') == 'complete')
        completion['properties']['requested_check_ids']['const'] = sorted(requested_check_ids)
        return bound

    def _advance_inspection(self, pending_reads, path, result):
        """Accept contiguous, source-bound broker pages, never a clipped receipt."""
        entry = next(item for item in self.tool_session.baseline_manifest.entries if item.path == path)
        value = result.value
        offset = pending_reads[path]
        if (not isinstance(value, dict) or value.get('path') != path
            or value.get('sha256') != entry.sha256 or value.get('byte_offset') != offset
            or type(value.get('byte_offset')) is not int
            or type(value.get('selected_byte_length')) is not int
            or value.get('selected_byte_length') != entry.byte_length
            or not isinstance(value.get('content'), str)):
            raise ActionValidationError('required inspection receipt is invalid')
        size = len(value['content'].encode('utf-8'))
        cursor = offset + size
        if size > 1024 or cursor > entry.byte_length:
            raise ActionValidationError('required inspection receipt exceeds its bounds')
        if cursor == entry.byte_length and value.get('next_byte_offset') is None and not result.truncated:
            del pending_reads[path]
        elif (size > 0 and cursor < entry.byte_length and result.truncated
              and type(value.get('next_byte_offset')) is int and value['next_byte_offset'] == cursor):
            pending_reads[path] = cursor
        else:
            raise ActionValidationError('required inspection receipt does not make contiguous progress')

    @staticmethod
    def _inspection_schema(schema, pending_reads):
        """Narrow existing broker authority; provider bypasses are checked above."""
        branch = next((item for item in schema['anyOf']
            if item['properties'].get('name', {}).get('const') == 'read_file'), None)
        if branch is None:
            raise ActionValidationError('required inspection tool is unavailable')
        branch = deepcopy(branch)
        arguments = branch['properties']['arguments']
        properties = arguments['properties']
        candidates = set(properties['path'].get('enum', ()))
        if not set(pending_reads).issubset(candidates):
            raise ActionValidationError('required inspection source is unavailable')
        properties['path']['enum'] = sorted(pending_reads)
        properties['max_bytes']['const'] = 1024
        properties['start_line']['const'] = 1
        properties['end_line'] = {'type': 'null', 'const': None}
        arguments['required'] = sorted(set(arguments.get('required', ())) | {'max_bytes'})
        branches = []
        for offset in sorted(set(pending_reads.values())):
            page = deepcopy(branch)
            arguments = page['properties']['arguments']
            arguments['properties']['path']['enum'] = sorted(
                path for path, cursor in pending_reads.items() if cursor == offset)
            arguments['properties']['byte_offset']['const'] = offset
            if offset:
                arguments['required'] = sorted(set(arguments['required']) | {'byte_offset'})
            branches.append(page)
        return {'anyOf': branches, '$defs': {}}

    @staticmethod
    def _missing_import_schema(schema, pending_creates):
        """Narrow generation to one missing module creation at a time."""
        branch = next((item for item in schema['anyOf']
            if item['properties'].get('name', {}).get('const') == 'apply_patch'), None)
        variants = schema.get('$defs', {}).get('PatchEdit', {}).get('anyOf', ())
        create = next((item for item in variants
            if item['properties']['operation'].get('const') == 'create'), None)
        if branch is None or create is None:
            raise ActionValidationError('missing imported source cannot be created')
        branch = deepcopy(branch)
        edits = branch['properties']['arguments']['properties']['edits']
        edits['minItems'] = edits['maxItems'] = 1
        choices = []
        for path in sorted(pending_creates):
            item = deepcopy(create)
            item['properties']['path']['const'] = path
            choices.append(item)
        return {'anyOf': [branch], '$defs': {'PatchEdit': {'anyOf': choices}}}

    @staticmethod
    def _is_missing_import_create(action, pending_creates):
        if not isinstance(action, ToolAction) or action.name != 'apply_patch':
            return False
        edits = action.arguments.get('edits')
        return (isinstance(edits, list) and len(edits) == 1
                and isinstance(edits[0], dict)
                and edits[0].get('operation') == 'create'
                and edits[0].get('path') in pending_creates)

    async def _require_health(self, cancel: CancellationToken) -> None:
        try:
            health = await await_with_cancel(
                self.provider.health(),
                cancel=cancel,
                timeout_seconds=min(self.request_timeout_seconds, 30.0),
            )
        except (InferenceCancelledError, ProviderTimeoutError):
            raise
        except Exception as exc:
            raise ProviderHealthError("provider health check failed") from exc
        if health.provider != self.provider_name or health.model != self.model:
            raise ProviderHealthError("provider health identity does not match the session")
        if health.status is not ProviderHealthStatus.HEALTHY:
            raise ProviderHealthError("provider reported an unhealthy runtime")

    def _new_uuid4(self) -> UUID:
        value = self.uuid_factory()
        if not isinstance(value, UUID) or value.version != 4:
            raise ValueError("worker UUID factory must return UUID4 values")
        return value

    def _validate_response(self, request: ModelRequest, response: ModelResponse) -> None:
        if response.call_id != request.call_id:
            raise ProviderProtocolError("provider response belongs to another call")
        if response.provider != request.provider or response.model != request.model:
            raise ProviderProtocolError("provider response identity differs from the request")

    @staticmethod
    def _audit_accepted(
        turn: int,
        request: ModelRequest,
        response: ModelResponse,
        action: ToolAction | CompletionAction,
        *,
        tool_request: ToolRequest | None = None,
        tool_result: ToolResult | None = None,
    ) -> ModelExchangeAudit:
        return ModelExchangeAudit(
            turn=turn,
            request=request,
            request_hash=model_hash(request),
            response=response,
            response_hash=model_hash(response),
            action=action,
            tool_request=tool_request,
            tool_result=tool_result,
            outcome=AuditOutcome.ACCEPTED,
        )

    def _audit_failure(
        self,
        turn: int,
        request: ModelRequest,
        exc: Exception,
        *,
        response: ModelResponse | None = None,
        action: ToolAction | CompletionAction | None = None,
    ) -> None:
        if isinstance(exc, InferenceCancelledError):
            outcome = AuditOutcome.CANCELLED
        elif isinstance(exc, ProviderTimeoutError):
            outcome = AuditOutcome.TIMEOUT
        elif response is not None:
            outcome = AuditOutcome.REJECTED
        else:
            outcome = AuditOutcome.PROVIDER_ERROR
        self._audits.append(
            ModelExchangeAudit(
                turn=turn,
                request=request,
                request_hash=model_hash(request),
                response=response,
                response_hash=model_hash(response) if response is not None else None,
                action=action,
                outcome=outcome,
                error_class=type(exc).__name__,
            )
        )
