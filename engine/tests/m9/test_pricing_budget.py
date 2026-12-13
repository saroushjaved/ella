from __future__ import annotations

import threading
from uuid import uuid4

import pytest

from localforge.domain.events import BillingState
from localforge.errors import BudgetExceededError, PersistenceError
from localforge.persistence.store import BudgetCaps
from localforge.supervisor.budget import BudgetGovernor, UsageSettler
from localforge.supervisor.pricing import standard_astra_price_snapshot
from localforge.supervisor.protocol import SupervisorUsage


def caps(*, calls: int = 6, project_cost: int = 3_000_000) -> BudgetCaps:
    return BudgetCaps(
        max_calls_per_project=calls, max_input_tokens_per_call=20_000,
        max_output_tokens_per_call=3_000, max_project_cost_microusd=project_cost,
        max_global_cost_microusd_per_day=10_000_000,
    )


def test_integer_price_snapshot_weights_all_token_kinds() -> None:
    price = standard_astra_price_snapshot()
    usage = SupervisorUsage(
        input_tokens=100, cached_input_tokens=20, cache_write_tokens=10,
        output_tokens=5,
    )
    assert usage.ordinary_input_tokens == 70
    assert price.actual_cost(usage) == 1_095
    assert price.worst_case_cost(20_000, 3_000) == 400_000


def test_reserve_settle_and_unknown_are_durable(
    state_store, project, task
) -> None:
    price = standard_astra_price_snapshot()
    governor = BudgetGovernor(state_store, caps(), price)
    settler = UsageSettler(state_store, price)
    settled_call = governor.reserve(
        project_id=project.id, task_id=task.id, attempt_id=None,
        request_key="settled", input_tokens=1_000, output_tokens=100,
    )
    settled = settler.settle(
        settled_call, response_id="resp_1",
        usage=SupervisorUsage(input_tokens=800, output_tokens=40),
    )
    assert settled.billing_state is BillingState.SETTLED
    reservation = state_store.get_budget_reservation(settled.reservation_id)
    assert reservation is not None and reservation.state.value == "settled"
    assert reservation.actual_cost_microusd == 10_000

    unknown_call = governor.reserve(
        project_id=project.id, task_id=task.id, attempt_id=None,
        request_key="unknown", input_tokens=1_000, output_tokens=100,
    )
    unknown = settler.unknown(unknown_call)
    assert unknown.billing_state is BillingState.UNKNOWN
    reservation = state_store.get_budget_reservation(unknown.reservation_id)
    assert reservation is not None and reservation.state.value == "unknown"
    with pytest.raises(PersistenceError, match="already final"):
        settler.settle(
            unknown, response_id="resp_late",
            usage=SupervisorUsage(input_tokens=1, output_tokens=1),
        )


def test_governor_budget_race_admits_only_one(state_store, project, task) -> None:
    price = standard_astra_price_snapshot()
    barrier = threading.Barrier(2)
    outcomes: list[str] = []

    def reserve(request_key: str) -> None:
        governor = BudgetGovernor(state_store, caps(calls=1), price)
        barrier.wait()
        try:
            governor.reserve(
                project_id=project.id, task_id=task.id, attempt_id=None,
                request_key=request_key, input_tokens=1_000, output_tokens=100,
            )
            outcomes.append("reserved")
        except BudgetExceededError:
            outcomes.append("blocked")

    threads = [threading.Thread(target=reserve, args=(f"race-{uuid4()}",)) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert all(not thread.is_alive() for thread in threads)
    assert sorted(outcomes) == ["blocked", "reserved"]
