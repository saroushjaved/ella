# Subscription transport failure evidence

The single authorized V36 pilot completed on 2026-11-01. It integrated one of
five tasks, then paused after one unresolved supervisor call. There is no
verified response ID or token usage, and no guided repair was authorized. All
18 owned verification runs stopped; the final Linux and process audits passed.
The immutable result is `logs/m11-v36-pilot-result-20261101.json`.

V36 erased its temporary transport directory and discarded captured subprocess
errors. Its failure event retained only `unknown_billing_outcome`. The precise
transport failure cannot be established from this evidence. The reservation
and no-resend fence remain in force. The one-pilot authorization is used.

V37 adds durable diagnostic events for reserved subscription calls that fail.
It records a fixed failure stage, fixed diagnostic hint, process status,
bounded capture sizes and SHA256 fingerprints. It never logs captured text,
model output, prompts, paths, environment values or arbitrary exception text.
Hints are observations, never evidence that a request was unbilled. Timeout,
capture overflow, launch, process-exit and protocol failures retain the same
UNKNOWN billing behavior. No provider settings, isolation profile, security
pins, limits, fixture contents or worker generation behavior change.

Affected files: `supervisor/_codex_diagnostics.py`,
`supervisor/_codex_process.py`, `supervisor/codex_subscription.py`, and offline
regressions under `tests/m9`. This is ordinary failure observability within the
approved M11 interfaces; it does not add an execution backend or change the
architecture. Validate offline process bounds, failure privacy, durable event
readback, unchanged billing fences, and the full suite. Any future live trial
needs its own explicit authorization and fresh source/package qualification.

Validation completed on 2026-11-01 from the workspace root:

| Check | Result | Evidence |
| --- | --- | --- |
| Offline process/transport/privacy/fence regression | 63 passed, 7.26s | `logs/m11-v37-diagnostics-focused-20261101.{log,xml}` |
| Full regression | 1,153 passed, one known symlink-privilege skip, 532.16s | `logs/m11-v37-full-20261101.{log,xml}` |
| Scoped Ruff and script compilation | Passed | `logs/m11-v37-lint-20261101.log` |
| Offline wheel and isolated inspection | Passed, all 110 Python modules match source | `logs/m11-v37-{wheel,package}-20261101.log` |
| Pinned CLI argument grammar, `--help` only | Passed, no prompt or model request | `logs/m11-v37-cli-grammar-20261101.json` |
| Fresh Linux isolation/network/resource/output/tamper/cancellation/recovery | All passed | `build/linux-vm/q37-1/qualification.json` |
| Three fixed native prerequisites and operational regression | Passed; 94 tests, 112.09s | `build/m37op1/qualification.json` |
| Final identity/idle-container/model-process audits | Passed, empty inventories | `logs/m11-v37-final-{audit,processes}-20261101.json` |

Implementation SHA256:
`e804fa040818bbb3ee724ef6050d91a30bd003a1a5fc8ee88a39244c791f0427`.
Wheel SHA256:
`20aee4ba68effa75d227285bcfbb564503a574c38c9784ad95351525859f740c`.
Only two pre-existing production modules changed and one diagnostics module was
added; comparison with the retained V36 wheel is in
`logs/m11-v37-source-diff-20261101.json`. No V37 cloud calls or quality trials
ran. The qualified VM remains intentionally running. Immutable qualification is
`logs/m11-v37-qualification-20261101.json`; the current checkpoint points to it.
This fixes failure evidence loss; it cannot reconstruct the discarded V36
response or establish the cause or billing outcome of that call. M11 remains
open until representative acceptance, reproducibility and comparisons pass.
