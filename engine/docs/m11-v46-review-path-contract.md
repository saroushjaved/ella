# M46 reviewer path contract (2026-11-02 Asia/Karachi)

M11 remains in_progress. Production change: src/localforge/agents/reviewer.py only.
New permanent regressions: tests/m11/test_review_path_contract.py. Active handoff
updates: implementation.md and progress.md. Historical M45 audit evidence remains intact.

The new regression suite reproduced 13 failures before implementation (exit1,
4.61s). Invalid Windows paths before/after an actionable caller, in later findings,
and in recommended scope bypassed normal review-contract rejection. The conductor
probe reproduced an escaped PathSecurityError, RUNNING attempt and ACTIVE task.

Reviewer admission now validates all recommended paths and, for diagnostic reviews,
all affected paths using validate_relative_path before connectivity can short-circuit.
Only PathSecurityError from these model-path validations is translated to a bounded
ActionValidationError, with cause preserved, before the existing rejected audit.
The conductor's existing InferenceError settlement path now handles the output.
No broad repository/filesystem error catch was added. Valid read-only dependency
paths remain legal evidence alongside a writable caller.

Focused requested suites plus new regressions:97passed/60.39s,exit0. This includes
ordinary pass/legacy compatibility, exact-target feedback, valid file/directory
scopes, no-op/retry limits, M44 finish guards and M42 truncation recovery. New tests
verify error_class=ActionValidationError, rejected audit, one reviewer request,
FAILED review attempt, task not ACTIVE, unchanged UNKNOWN failure classification,
and no third worker. Full regression:1,249passed/one known Windows symlink-privilege skip,539.47s,exit0.
Session53134 exited and is closed; no owned test process remains pending.
Source identity: fc1e3d62c727e2d375abacdbc9ed530db7be8aad3d3cc192660ddab349cda851.

Commands run from D:\003-Work\007-Agentic_Handler with .\.venv\Scripts\python.exe
-m pytest -q. Red selects tests/m11/test_review_path_contract.py; focused selects
the twelve requested suites plus that file. Full selects the default existing suite.
Each uses --basetemp=.test-tmp-m46-{red,focused,full} and
--junitxml=logs/m11-v46-{red,focused,full}-20261102.xml; matching .log files retained.
Exact command arrays, counts, durations and artifact hashes are recorded in
logs/m11-v46-validation-20261102.json.

No prompt/schema/feedback/conductor changes. Worker-v16/reviewer-v3 and the
2,995-byte worker prompt remain unchanged. No model, scope, quota, attempt,
permission or cloud-boundary changes; no architecture deviation. WorkerLimitError
failure accounting is still a separate follow-up.

Live model success is unverified. No inference, benchmark, VM installation,
qualification, promotion, comparison or cloud call was launched. Stop after tests
and handoff. New source requires its own snapshot, inspected wheel, native and
operational qualification before a separately authorized fresh benchmark. Old M44
seals, controller hash and trial roots remain untouched.
