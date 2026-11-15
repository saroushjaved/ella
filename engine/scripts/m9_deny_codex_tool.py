"""Deny every supported Codex tool call from the exceptional supervisor."""

from __future__ import annotations

import json


def main() -> int:
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": "LocalForge supervisor decisions are text only.",
        }
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
