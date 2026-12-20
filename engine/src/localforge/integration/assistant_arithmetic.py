"""Checked subtraction for local chat. No execution, model output or saved state."""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

# Only accept complete integer expressions or explicit same-unit allocations.
# An ambiguous change must not silently revive a previous figure.
_NUMBER = r"[0-9]{1,9}"
_UNIT = r"hours?|minutes?|seconds?"
_LABEL = r"[a-z]+(?:[ -][a-z]+){0,4}"
_MINUS = r"(?:\s+minus\s+|\s*[-−]\s*)"
_EXPRESSION = re.compile(
    rf"(?:calculate\s+|what is\s+)?({_NUMBER}(?:{_MINUS}{_NUMBER}){{1,8}})"
    r"[.?]?(?:\s+(?:reply|respond|answer) with (?:just |only )?(?:the )?(?:number|result)\.?)?"
)
_TOTAL = re.compile(rf"\b(?:i have|we have|there are|total(?: time)? is)\s+({_NUMBER})\s+({_UNIT})\b")
_ITEM = re.compile(rf"({_NUMBER})(?:\s+({_UNIT}))?\s+for\s+({_LABEL})")
_CHANGE = re.compile(
    rf"(?:change|set|update|revise|adjust|increase|decrease)\s+(?:the\s+)?"
    rf"({_LABEL})\s+to\s+({_NUMBER})(?:\s+({_UNIT}))?[.!?]?"
)
_REMAINING = re.compile(
    rf"\b(?:time|{_UNIT})\s+(?:(?:is|are|do (?:i|we) have)\s+)?(?:remain\w*|left)\b"
)
_RECHECK = re.compile(
    r"\b(?:show|verify|check|double[- ]check|recheck|repeat|explain)\s+"
    r"(?:(?:the|each|that|my|your|all|every|previous)\s+){0,2}"
    r"(?:calculation|subtractions?|arithmetic|steps)\b"
)


def _unit(value: str) -> str:
    return value.rstrip("s") + "s"


@dataclass
class _Allocation:
    total: int
    unit: str
    amounts: dict[str, int]


def _subtract(total: int, amounts: Iterable[int], unit: str = "") -> dict:
    remaining, steps = total, []
    for amount in amounts:
        steps.append(f"{remaining} - {amount} = {remaining - amount}")
        remaining -= amount
    return {"unit": unit, "remaining": remaining, "steps": steps}


def _initial(text: str, total: re.Match) -> _Allocation | None:
    unit = _unit(total[2])
    tail = text[total.end():].lstrip(" .,;:")
    tail = re.sub(r"^(?:allow|spend|reserve|allocate|budget|use|set aside)\s+", "", tail)
    # Require the complete list, including the labels, before using any numbers.
    items = re.split(r"[.;?!]", tail, maxsplit=1)[0]
    amounts = {}
    for part in re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+", items):
        item = _ITEM.fullmatch(part)
        if not item or (item[2] and _unit(item[2]) != unit) or item[3] in amounts:
            return None
        amounts[item[3]] = int(item[1])
    if not 1 <= len(amounts) <= 8 or re.search(r"\d", tail[len(items):]):
        return None
    return _Allocation(int(total[1]), unit, amounts)


def checked_subtraction(prompt: str, history: list[dict]) -> dict | None:
    """Rebuild a calculation using only the visible user turns in this conversation."""
    current = " ".join(prompt.lower().split())
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", current):
        return None  # Bare ISO date.
    expr = _EXPRESSION.fullmatch(current)
    if expr:
        total, *amounts = map(int, re.split(_MINUS, expr[1]))
        return _subtract(total, amounts)
    if not (_REMAINING.search(current) or _RECHECK.search(current)):
        return None

    plan = None
    for message in [entry["text"] for entry in history if entry["role"] == "user"] + [prompt]:
        text = " ".join(message.lower().split())
        total = _TOTAL.search(text)
        if total:
            plan = _initial(text, total)
        elif plan:
            first, _, rest = text.partition(".")
            change = _CHANGE.fullmatch(first)
            if change:
                label = re.sub(r" (?:portion|time|duration|allocation)$", "", change[1])
                if (label not in plan.amounts or re.search(r"\d", rest)
                        or change[3] and _unit(change[3]) != plan.unit):
                    plan = None
                else:
                    plan.amounts[label] = int(change[2])
            elif re.search(r"\d", text) or not (_REMAINING.search(text) or _RECHECK.search(text)):
                plan = None
    if not plan:
        return None
    requested = {_unit(m[0]) for m in re.finditer(rf"\b{_UNIT}\b", current)}
    if requested - {plan.unit}:
        return None  # No implicit conversions.
    amounts = plan.amounts.copy()
    if "first" in current:
        # Respect an explicit order when all named activities are identified.
        first = [label for label in amounts if f"{label} first" in current]
        if len(first) != 1:
            return None
        amounts = {first[0]: amounts[first[0]], **amounts}
    return _subtract(plan.total, amounts.values(), plan.unit)
