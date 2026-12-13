"""Durable reserve-before-send and settle-after-response budget control."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from uuid import UUID, uuid4

from localforge.domain.events import BillingState
from localforge.errors import PersistenceError, UnknownBillingOutcomeError
from localforge.persistence.store import (
    BillingUpdate,
    BudgetCaps,
    BudgetRequest,
    ModelCallRecord,
    StateStore,
)
from localforge.supervisor.pricing import PriceSnapshot
from localforge.supervisor.protocol import SupervisorUsage


class BudgetGovernor:
    def __init__(
        self,
        store: StateStore,
        caps: BudgetCaps,
        price: PriceSnapshot,
        *,
        new_uuid: Callable[[], UUID] = uuid4,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.store = store
        self.caps = caps
        self.price = price
        self._new_uuid = new_uuid
        # A reservation and its later settlement must share the store's clock;
        # otherwise a deterministic/recovered store can appear to move backward.
        self._clock = clock or store._now

    def reserve(
        self,
        *,
        project_id: UUID,
        task_id: UUID | None,
        attempt_id: UUID | None,
        request_key: str,
        input_tokens: int,
        output_tokens: int,
    ) -> ModelCallRecord:
        existing = self.store.get_model_call_by_request_key(request_key)
        if existing is not None:
            expected_cost = self.price.worst_case_cost(input_tokens, output_tokens)
            if (
                existing.project_id != project_id
                or existing.task_id != task_id
                or existing.attempt_id != attempt_id
                or existing.model != self.price.model
                or existing.reserved_input_tokens != input_tokens
                or existing.reserved_output_tokens != output_tokens
                or existing.reserved_cost_microusd != expected_cost
            ):
                raise PersistenceError("request key is bound to a different model call")
            return existing
        reservation_id = self._new_uuid()
        call_id = self._new_uuid()
        cost = self.price.worst_case_cost(input_tokens, output_tokens)
        now = self._clock()
        with self.store.database.transaction() as tx:
            if self.price.provider == "chatgpt":
                unresolved = tx.execute(
                    "SELECT id FROM model_calls WHERE project_id=? AND provider='chatgpt' "
                    "AND billing_state IN ('reserved','unknown') LIMIT 1",
                    (str(project_id),),
                ).fetchone()
                if unresolved is not None:
                    raise UnknownBillingOutcomeError(
                        "project has a pending or unresolved subscription outcome"
                    )
            self.store.reserve_budget(
                BudgetRequest(
                    reservation_id=reservation_id,
                    project_id=project_id,
                    task_id=task_id,
                    request_key=request_key,
                    reserved_input_tokens=input_tokens,
                    reserved_output_tokens=output_tokens,
                    reserved_cost_microusd=cost,
                ),
                self.caps,
                transaction=tx,
            )
            call = ModelCallRecord(
                id=call_id,
                project_id=project_id,
                task_id=task_id,
                attempt_id=attempt_id,
                reservation_id=reservation_id,
                role="supervisor",
                provider=self.price.provider,
                model=self.price.model,
                request_key=request_key,
                reserved_input_tokens=input_tokens,
                reserved_output_tokens=output_tokens,
                reserved_cost_microusd=cost,
                price_snapshot=self.price.model_dump(mode="json"),
                billing_state=BillingState.RESERVED,
                version=0,
                created_at=now,
                updated_at=now,
            )
            self.store.create_model_call(call, transaction=tx)
        return call

    def release(self, call: ModelCallRecord) -> ModelCallRecord:
        return self.store.update_model_call_billing(
            call.id,
            BillingUpdate(state=BillingState.RELEASED),
            expected_version=call.version,
        )


class UsageSettler:
    def __init__(self, store: StateStore, price: PriceSnapshot) -> None:
        self.store = store
        self.price = price

    def settle(
        self,
        call: ModelCallRecord,
        *,
        response_id: str,
        usage: SupervisorUsage,
    ) -> ModelCallRecord:
        if usage.input_tokens > call.reserved_input_tokens:
            return self.unknown(call, response_id=response_id, usage=usage)
        if usage.output_tokens > call.reserved_output_tokens:
            return self.unknown(call, response_id=response_id, usage=usage)
        return self.store.update_model_call_billing(
            call.id,
            BillingUpdate(
                provider_response_id=response_id,
                usage=usage.model_dump(mode="json"),
                actual_cost_microusd=self.price.actual_cost(usage),
                state=BillingState.SETTLED,
            ),
            expected_version=call.version,
        )

    def unknown(
        self, call: ModelCallRecord, *, response_id: str | None = None,
        usage: SupervisorUsage | None = None,
    ) -> ModelCallRecord:
        return self.store.update_model_call_billing(
            call.id,
            BillingUpdate(
                provider_response_id=response_id, state=BillingState.UNKNOWN,
                usage=usage.model_dump(mode="json") if usage is not None else None,
            ),
            expected_version=call.version,
        )
