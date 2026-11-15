"""Provider-neutral local inference and structured-action contracts."""

from __future__ import annotations

import asyncio
import hashlib
import json
import threading
from collections.abc import Awaitable, Callable
from enum import StrEnum
from typing import Annotated, Any, Literal, Protocol
from uuid import UUID

from pydantic import (
    UUID4,
    Field,
    JsonValue,
    TypeAdapter,
    field_validator,
    model_validator,
)

from localforge.domain._base import (
    LongText,
    RelativePath,
    SchemaModel,
    Sha256,
    ShortText,
    UtcDateTime,
    ensure_unique,
    structured_size,
)
from localforge.domain.events import ModelUsage
from localforge.domain.execution import ReviewFinding, ReviewVerdict
from localforge.errors import (
    ActionValidationError,
    InferenceCancelledError,
    ProviderTimeoutError,
)
from localforge.serialization import canonical_json_bytes
from localforge.tools.contracts import ToolName, ToolRequest, ToolResult

MAX_MESSAGE_CHARS = 1_048_576
MAX_RESPONSE_CHARS = 1_048_576
MAX_RESPONSE_SCHEMA_BYTES = 256 * 1024


def sampling_temperature(value: float) -> float:
    if type(value) not in {int,float} or not 0 <= value <= 2:
        raise ValueError('sampling temperature is outside policy')
    return float(value)


class ModelRole(StrEnum):
    WORKER = "worker"
    REVIEWER = "reviewer"
    PLANNER = "planner"


class MessageRole(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"


class FinishReason(StrEnum):
    STOP = "stop"
    LENGTH = "length"


class ProviderHealthStatus(StrEnum):
    HEALTHY = "healthy"
    UNHEALTHY = "unhealthy"


class ModelMessage(SchemaModel):
    role: MessageRole
    content: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)

    @field_validator("content")
    @classmethod
    def content_is_nul_free(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("model messages must not contain NUL")
        return value


class ModelRequest(SchemaModel):
    call_id: UUID4
    operation_id: UUID4
    session_id: UUID4 | None = None
    attempt_id: UUID4 | None = None
    role: ModelRole
    provider: ShortText
    model: ShortText
    source_hash: Sha256
    context_hash: Sha256
    prompt_version: ShortText
    # A 256-turn worker begins with two messages and appends one assistant/tool
    # result pair after each nonterminal turn: 2 + (2 * 255) == 512.
    messages: tuple[ModelMessage, ...] = Field(min_length=2, max_length=512)
    response_schema: dict[str, JsonValue]
    estimated_input_tokens: int = Field(ge=1, le=1_000_000)
    max_input_tokens: int = Field(ge=1, le=1_000_000)
    max_output_tokens: int = Field(ge=1, le=100_000)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0, allow_inf_nan=False)
    timeout_seconds: float = Field(default=300.0, gt=0.0, le=3600.0, allow_inf_nan=False)

    @model_validator(mode="after")
    def request_is_bounded(self) -> ModelRequest:
        if self.messages[0].role is not MessageRole.SYSTEM:
            raise ValueError("the first model message must be a trusted system message")
        if self.role is not ModelRole.PLANNER and (
            self.session_id is None or self.attempt_id is None
        ):
            raise ValueError("worker and reviewer requests require session and attempt IDs")
        if self.estimated_input_tokens > self.max_input_tokens:
            raise ValueError("estimated input exceeds the request input limit")
        if structured_size(self.response_schema) > MAX_RESPONSE_SCHEMA_BYTES:
            raise ValueError("response schema exceeds 256 KiB")
        return self


class ModelResponse(SchemaModel):
    call_id: UUID4
    response_id: ShortText
    provider: ShortText
    model: ShortText
    content: str = Field(min_length=1, max_length=MAX_RESPONSE_CHARS)
    finish_reason: FinishReason
    usage: ModelUsage

    @model_validator(mode="after")
    def response_is_bound_to_usage(self) -> ModelResponse:
        if self.usage.call_id != self.call_id:
            raise ValueError("response usage belongs to another call")
        if self.usage.provider != self.provider or self.usage.model != self.model:
            raise ValueError("response usage provider/model does not match the response")
        if self.usage.request_id != self.response_id:
            raise ValueError("response usage request ID does not match the response")
        return self


class ProviderHealth(SchemaModel):
    provider: ShortText
    model: ShortText
    status: ProviderHealthStatus
    detail: LongText
    checked_at: UtcDateTime


class InferenceProvider(Protocol):
    async def complete(
        self,
        request: ModelRequest,
        *,
        cancel: CancellationToken,
    ) -> ModelResponse: ...

    async def health(self) -> ProviderHealth: ...


class CancellationToken:
    """One-way cancellation fence shared across operation threads and loops."""

    __slots__ = ("_lock", "_reason", "_waiters")

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._reason: str | None = None
        self._waiters: dict[asyncio.Future[str], asyncio.AbstractEventLoop] = {}

    @property
    def cancelled(self) -> bool:
        return self.reason is not None

    @property
    def reason(self) -> str | None:
        with self._lock:
            return self._reason

    def cancel(self, reason: str = "cancelled") -> None:
        if not isinstance(reason, str) or not reason.strip() or len(reason) > 256:
            raise ValueError("cancellation reason must be 1..256 nonblank characters")
        with self._lock:
            if self._reason is not None:
                return
            self._reason = reason.strip()
            notification = self._reason
            waiters = tuple(self._waiters.items())
            self._waiters.clear()
        for future, loop in waiters:
            try:
                loop.call_soon_threadsafe(self._notify, future, notification)
            except RuntimeError:
                # A closed loop has no running operation to notify. Later waits
                # still observe the permanent cancellation reason above.
                if not loop.is_closed():
                    raise

    @staticmethod
    def _notify(future: asyncio.Future[str], reason: str) -> None:
        if not future.done():
            future.set_result(reason)

    def raise_if_cancelled(self) -> None:
        reason = self.reason
        if reason is not None:
            raise InferenceCancelledError(reason)

    async def wait(self) -> str:
        loop = asyncio.get_running_loop()
        with self._lock:
            if self._reason is not None:
                return self._reason
            future = loop.create_future()
            self._waiters[future] = loop
        try:
            return await future
        finally:
            with self._lock:
                self._waiters.pop(future, None)


async def await_with_cancel[ResultT](
    operation: Awaitable[ResultT],
    *,
    cancel: CancellationToken,
    timeout_seconds: float,
) -> ResultT:
    """Race one awaitable against cancellation and a deterministic deadline."""

    cancel.raise_if_cancelled()
    task = asyncio.ensure_future(operation)
    cancelled = asyncio.create_task(cancel.wait())
    try:
        done, _ = await asyncio.wait(
            {task, cancelled},
            timeout=timeout_seconds,
            return_when=asyncio.FIRST_COMPLETED,
        )
        if cancelled in done:
            task.cancel()
            await _drain_cancelled(task)
            raise InferenceCancelledError(cancelled.result())
        if task in done:
            return task.result()
        task.cancel()
        await _drain_cancelled(task)
        raise ProviderTimeoutError("inference request exceeded its deadline")
    except asyncio.CancelledError as exc:
        task.cancel()
        await _drain_cancelled(task)
        raise InferenceCancelledError("inference task was cancelled") from exc
    finally:
        cancelled.cancel()
        await _drain_cancelled(cancelled)


async def _drain_cancelled(task: asyncio.Future[Any]) -> None:
    try:
        await task
    except (asyncio.CancelledError, Exception):  # noqa: BLE001, S110 - drain outcome
        pass


class ToolAction(SchemaModel):
    action: Literal["tool"]
    name: ToolName
    reasoning: str | None = Field(default=None, min_length=1, max_length=512)
    arguments: dict[str, JsonValue]


class CompletionAction(SchemaModel):
    action: Literal["complete"]
    summary: LongText
    changed_paths: tuple[RelativePath, ...] = Field(default=(), max_length=128)
    requested_check_ids: tuple[ShortText, ...] = Field(default=(), max_length=64)
    risks: tuple[LongText, ...] = Field(default=(), max_length=32)

    @model_validator(mode="after")
    def lists_are_unique(self) -> CompletionAction:
        ensure_unique(self.changed_paths, "changed_paths")
        ensure_unique(self.requested_check_ids, "requested_check_ids")
        return self


class ReviewAction(SchemaModel):
    action: Literal["review"] = "review"
    reasoning: str | None = Field(default=None, min_length=1, max_length=512)
    verdict: ReviewVerdict
    findings: tuple[ReviewFinding, ...] = Field(default=(), max_length=128)
    confidence: float = Field(ge=0.0, le=1.0, allow_inf_nan=False)
    recommended_repair_scope: tuple[RelativePath, ...] = Field(default=(), max_length=64)

    @model_validator(mode="after")
    def verdict_is_consistent(self) -> ReviewAction:
        if self.verdict is ReviewVerdict.PASS and self.findings:
            raise ValueError("passing review cannot contain findings")
        ensure_unique(self.recommended_repair_scope, "recommended_repair_scope")
        return self


class PlanTaskDraft(SchemaModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    title: ShortText
    description: LongText
    dependency_keys: tuple[str, ...] = Field(default=(), max_length=64)
    write_scope: tuple[RelativePath, ...] = Field(min_length=1, max_length=64)
    required_check_ids: tuple[ShortText, ...] = Field(min_length=1, max_length=64)
    priority: int = Field(default=0, ge=-1_000_000, le=1_000_000)

    @model_validator(mode="after")
    def draft_lists_are_unique(self) -> PlanTaskDraft:
        ensure_unique(self.dependency_keys, "dependency_keys")
        ensure_unique(self.write_scope, "write_scope")
        ensure_unique(self.required_check_ids, "required_check_ids")
        if self.key in self.dependency_keys:
            raise ValueError("a plan task cannot depend on itself")
        return self


class PlanAction(SchemaModel):
    action: Literal["plan"] = "plan"
    summary: LongText
    tasks: tuple[PlanTaskDraft, ...] = Field(min_length=1, max_length=256)

    @model_validator(mode="after")
    def task_graph_is_valid(self) -> PlanAction:
        keys = tuple(task.key for task in self.tasks)
        ensure_unique(keys, "task keys")
        known = set(keys)
        for task in self.tasks:
            unknown = set(task.dependency_keys) - known
            if unknown:
                raise ValueError(
                    f"plan task {task.key} has unknown dependencies: {sorted(unknown)}"
                )
        visiting: set[str] = set()
        visited: set[str] = set()
        graph = {task.key: task.dependency_keys for task in self.tasks}

        def visit(key: str) -> None:
            if key in visiting:
                raise ValueError("plan task dependencies contain a cycle")
            if key in visited:
                return
            visiting.add(key)
            for dependency in graph[key]:
                visit(dependency)
            visiting.remove(key)
            visited.add(key)

        for key in keys:
            visit(key)
        return self


type WorkerAction = Annotated[
    ToolAction | CompletionAction,
    Field(discriminator="action"),
]
type StructuredAction = Annotated[
    ToolAction | CompletionAction | ReviewAction | PlanAction,
    Field(discriminator="action"),
]

WORKER_ACTION_ADAPTER = TypeAdapter(WorkerAction)
REVIEW_ACTION_ADAPTER = TypeAdapter(ReviewAction)
PLAN_ACTION_ADAPTER = TypeAdapter(PlanAction)
STRUCTURED_ACTION_ADAPTER = TypeAdapter(StructuredAction)


def _reject_duplicate_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ActionValidationError(f"model action repeats object key {key!r}")
        result[key] = value
    return result


def strict_json_document(value: str) -> dict[str, Any]:
    try:
        document = json.loads(
            value,
            object_pairs_hook=_reject_duplicate_pairs,
            parse_constant=lambda constant: (_ for _ in ()).throw(
                ActionValidationError(f"model action contains invalid number {constant}")
            ),
        )
    except ActionValidationError:
        raise
    except (json.JSONDecodeError, UnicodeError, TypeError) as exc:
        raise ActionValidationError("model output is not one JSON object") from exc
    if not isinstance(document, dict):
        raise ActionValidationError("model output must contain exactly one action object")
    return document


def _parse_action(value: str, adapter: TypeAdapter[Any]) -> Any:
    document = strict_json_document(value)
    try:
        encoded = json.dumps(
            document,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
        return adapter.validate_json(encoded)
    except Exception as exc:
        if isinstance(exc, ActionValidationError):
            raise
        raise ActionValidationError("model output does not match the required action schema") from exc


def parse_worker_action(value: str) -> ToolAction | CompletionAction:
    return _parse_action(value, WORKER_ACTION_ADAPTER)


def parse_review_action(value: str) -> ReviewAction:
    return _parse_action(value, REVIEW_ACTION_ADAPTER)


def parse_plan_action(value: str) -> PlanAction:
    return _parse_action(value, PLAN_ACTION_ADAPTER)


def action_schema(adapter: TypeAdapter[Any]) -> dict[str, JsonValue]:
    return adapter.json_schema(mode="validation")  # type: ignore[return-value]


def worker_action_schema() -> dict[str, JsonValue]:
    schema = action_schema(WORKER_ACTION_ADAPTER)
    completion = schema["$defs"]["CompletionAction"]
    completion["required"] = [
        "action", "summary", "changed_paths", "requested_check_ids", "risks",
    ]
    return schema


def worker_tool_schema() -> dict[str, JsonValue]:
    """Constrain a coding worker to tools until its required local work is done."""

    return ToolAction.model_json_schema(mode="validation")  # type: ignore[return-value]


def review_action_schema() -> dict[str, JsonValue]:
    return action_schema(REVIEW_ACTION_ADAPTER)


def plan_action_schema() -> dict[str, JsonValue]:
    return action_schema(PLAN_ACTION_ADAPTER)


def model_hash(model: SchemaModel) -> str:
    return hashlib.sha256(canonical_json_bytes(model)).hexdigest()


class AuditOutcome(StrEnum):
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    TIMEOUT = "timeout"
    CANCELLED = "cancelled"
    PROVIDER_ERROR = "provider_error"


class ModelExchangeAudit(SchemaModel):
    turn: int = Field(ge=1, le=10_000)
    request: ModelRequest
    request_hash: Sha256
    response: ModelResponse | None = None
    response_hash: Sha256 | None = None
    action: StructuredAction | None = None
    tool_request: ToolRequest | None = None
    tool_result: ToolResult | None = None
    outcome: AuditOutcome
    error_class: ShortText | None = None

    @model_validator(mode="after")
    def audit_is_consistent(self) -> ModelExchangeAudit:
        if self.request_hash != model_hash(self.request):
            raise ValueError("audit request hash does not match the request")
        if (self.response is None) != (self.response_hash is None):
            raise ValueError("audit response and response_hash must appear together")
        if self.response is not None:
            if self.response.call_id != self.request.call_id:
                raise ValueError("audit response belongs to another request")
            if self.response_hash != model_hash(self.response):
                raise ValueError("audit response hash does not match the response")
        if (self.tool_request is None) != (self.tool_result is None):
            raise ValueError("tool request and result must appear together")
        if self.tool_request is not None:
            if self.tool_result is None or self.tool_request.call_id != self.tool_result.call_id:
                raise ValueError("audited tool result belongs to another request")
            if not isinstance(self.action, ToolAction):
                raise ValueError("audited tool execution requires a tool action")
            if (
                self.tool_request.operation_id != self.request.operation_id
                or self.tool_request.session_id != self.request.session_id
                or self.tool_request.attempt_id != self.request.attempt_id
                or self.tool_request.source_hash != self.request.source_hash
            ):
                raise ValueError("audited tool request is not bound to the model request")
            if (
                self.tool_request.name != self.action.name
                or self.tool_request.arguments != self.action.arguments
            ):
                raise ValueError("audited tool request differs from the model action")
        if self.outcome is AuditOutcome.ACCEPTED:
            if self.response is None or self.action is None or self.error_class is not None:
                raise ValueError("accepted audit requires response/action and forbids error")
            if isinstance(self.action, ToolAction) and self.tool_request is None:
                raise ValueError("accepted tool action requires its request and result")
        elif self.error_class is None:
            raise ValueError("non-accepted audit requires an error class")
        return self


class Clock(Protocol):
    def __call__(self) -> Any: ...


UuidFactory = Callable[[], UUID]
