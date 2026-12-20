"""Local-only plain text projections for ELLA's execution review."""
from __future__ import annotations

import json
import re
from uuid import UUID

from localforge.security import validate_relative_path


def label(value) -> str:
    return value if isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9_.-]{0,63}", value) else "unknown"


def digest(value) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value):
        raise ValueError("missing digest")
    return value


def _metric(data, name) -> str:
    return str(data[name]) if type(data.get(name)) is int and data[name] >= 0 else "unknown"


def _short(value) -> str:
    return str(UUID(value))[:8]


def _sha(value) -> str:
    return value if isinstance(value, str) and re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", value) else "unknown"


def _path(name: str) -> str:
    # Keep Unicode control characters, embedded delimiters and bidi overrides
    # visibly escaped, even for valid paths. Never interpret a path as markup.
    return json.dumps(validate_relative_path(name), ensure_ascii=True)


def plan_text(review: dict) -> tuple[str, bool]:
    lines = [f"{label(review['profile'])} · plan {digest(review['plan_sha256'])[:12]}"]
    complete = review["omitted"] == 0
    for step in review["steps"]:
        requires = ", ".join(_short(value) for value in step["requires"])
        scopes = ", ".join(_path(name) for name in step["scope"])
        checks = ", ".join(label(name) for name in step["checks"])
        text = (f"{_short(step['id'])} · {label(step['kind'])} · {label(step['status'])}"
                + (f" · after {requires}" if requires else "")
                + f"\n  Write scope {scopes}\n  Required checks {checks}")
        if len(json.dumps(lines + [text]).encode()) > 31000:
            complete = False
            break
        lines.append(text)
    if not complete:
        lines.append("Plan exceeds the desktop review limit. Use LocalForge to review the complete plan.")
    if review["attempts"]:
        lines.append("Recent attempts")
    for attempt in review["attempts"]:
        lines.append(f"{_short(attempt['task'])} · #{int(attempt['ordinal'])} · "
                     f"{label(attempt['kind'])} · {label(attempt['status'])}"
                     + (" · " + label(attempt["error"]) if attempt["error"] else ""))
    if review["changes"]:
        lines.append("Recent verified file changes")
    for entry in review["changes"]:
        paths = ", ".join(_path(name) for name in entry["paths"])
        text = f"{_sha(entry['sha'])[:12]} · {len(entry['paths'])} of {int(entry['total'])} · {paths}"
        if len(json.dumps(lines + [text]).encode()) > 41500:
            lines.append("Additional file changes omitted.")
            break
        lines.append(text)
    return "\n".join(lines), complete


def telemetry(result: dict) -> str:
    report = result["report"]
    tasks, verification = report["tasks"], report.get("verification", {})
    local, budget = report.get("local_usage", {}), report.get("budget", {})
    supervisor = report.get("supervisor_usage", {})
    states = tasks["by_state"]
    lines = [
        f"{states.get('integrated', 0)} of {int(tasks['total'])} tasks integrated"
        f" · {states.get('active', 0)} active · {states.get('blocked', 0)} blocked"
        f" · {states.get('pending', 0)} pending · {states.get('failed', 0)} failed",
        f"Checks · {verification.get('by_state', {}).get('pass', 0)} passing runs of {_metric(verification, 'total')}",
        f"Local · {_metric(local, 'recorded_calls')} calls"
        f" · {_metric(local, 'input_tokens')} input and {_metric(local, 'output_tokens')} output tokens",
        f"Supervisor · {'enabled' if budget.get('supervisor_enabled') else 'disabled'}"
        f" · {_metric(supervisor, 'recorded_calls')} calls · {_metric(supervisor, 'unresolved_calls')} unsettled"
        f" · {_metric(budget, 'available_calls')} calls left · {_metric(budget, 'available_cost_microusd')} µUSD left",
        f"Integration tip · {_sha(report.get('integration_tip'))}",
    ]
    if recovery := report.get("last_recovery_event"):
        lines.append(f"Last recovery · {label(recovery['event_type'])}")
    for item in report.get("active_tasks", [])[:4]:
        lines.append(f"Task {_short(item['task_id'])} · {label(item['status'])}")
    for action in report.get("current_worker_actions", [])[:4]:
        lines.append(f"{label(action['role'])} · {label(action['status'])} · {label(action['tool_name'])}")
    for step in report.get("verification_results", [])[:4]:
        lines.append(f"Verification {_short(step['run_id'])} · {label(step['status'])}")
        for command in step["commands"][:5]:
            code = command.get("exit_code")
            lines.append(f"  {label(command['command_id'])} · {label(command['status'])}"
                         + (f" · exit {code}" if type(code) is int else ""))
            for stream in ("stdout", "stderr"):
                if artifact := command.get(stream):
                    lines.append(f"  {stream} artifact · {digest(artifact['content_hash'])}")
    if operations := result.get("operations"):
        lines.append("Recent operations")
        for op in operations[:10]:
            lines.append(f"{_short(op['operation_id'])} · {label(op['command'])} · {label(op['status'])}"
                         + (f" · {label(op['error_type'])}" if op.get("error_type") else ""))
    if any(report.get("omitted_details", {}).values()):
        lines.append("Some details omitted by the conductor.")
    return "\n".join(lines)[:12000]
