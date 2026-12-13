import pytest
from pydantic import ValidationError

from localforge.context import (
    DEFAULT_CONTEXT_WINDOW,
    DEFAULT_INPUT_TOKEN_LIMIT,
    DEFAULT_OUTPUT_TOKEN_LIMIT,
    DEFAULT_SAFETY_MARGIN,
    ContextBudget,
    estimate_json_tokens,
    estimate_utf8_tokens,
)


def test_default_budget_matches_approved_4096_partition():
    assert DEFAULT_INPUT_TOKEN_LIMIT == 2_816
    assert DEFAULT_OUTPUT_TOKEN_LIMIT == 1_024
    assert DEFAULT_SAFETY_MARGIN == 256
    assert DEFAULT_INPUT_TOKEN_LIMIT + DEFAULT_OUTPUT_TOKEN_LIMIT + DEFAULT_SAFETY_MARGIN == DEFAULT_CONTEXT_WINDOW
    budget = ContextBudget()
    assert budget.input_limit == 2_816
    assert budget.reserved_tokens == 0
    assert budget.available_tokens == 2_816


def test_budget_explicitly_accounts_for_all_rendered_reserves():
    budget = ContextBudget(
        input_limit=1_000,
        rendered_message_tokens=100,
        tool_schema_tokens=200,
        tool_result_tokens=30,
        history_tokens=40,
    )
    assert budget.reserved_tokens == 370
    assert budget.available_tokens == 630
    assert ContextBudget.model_validate_json(budget.model_dump_json()) == budget


def test_budget_rejects_reserves_that_leave_no_task_context():
    with pytest.raises(ValidationError):
        ContextBudget(input_limit=100, rendered_message_tokens=100)


def test_utf8_byte_estimator_is_deterministic_and_conservative():
    assert estimate_utf8_tokens("abc") == 3
    assert estimate_utf8_tokens("é") == 2
    assert estimate_utf8_tokens("🙂") == 4
    assert estimate_json_tokens({"b": 1, "a": "é"}) == estimate_json_tokens({"a": "é", "b": 1})
