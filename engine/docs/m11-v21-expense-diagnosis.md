# M11 expense trial diagnosis — 2026-10-25

The fresh v21 trial completed with unsuccessful project acceptance. Native
execution worked. CSV export integrated; amount parsing, SQLite storage and
category totals blocked after their bounded local attempts, leaving the CLI
waiting on dependencies. This result does not establish V0.1 readiness.

The [sealed result](../logs/m11-v21-live-final-evidence-20261025.json) retains the
original source/settings pins, report and audit hashes, task outcomes, and stopped
guest ownership records. The original trial root is `build/m21live1`; it must not
be reset or relabeled as a result from a later implementation.

## Observed outcomes

| Task | Outcome | Retained evidence |
| --- | --- | --- |
| Amount parsing | Blocked after three attempts | The acceptance test reported a nonexistent `float.is_nan` method. The worker received that diagnostic but repeated unchanged patches or observations until the no-progress guard stopped it. |
| SQLite storage | Blocked after three attempts | Functional checks passed initially. Integration rejected Ruff import/type-annotation findings. Subsequent repair failed test collection with a missing source package, then ended with a protocol error. |
| Category totals | Blocked after three attempts | Repeated proposals copied the acceptance test into the production module, including its self-import. The broker rejected those patches before mutation. |
| CSV export | Integrated after one attempt | The first test caught a missing `io` import. The worker repaired it, then passed worker, conductor and integration checks. Published commit: `d9d26ae935f213cdf0a9e37a5a00368884955b0d`. |
| CLI | Pending | Three prerequisite tasks remained blocked. |

The project finished PAUSED with no active task or attempt. Its report records
10 attempts, 62 local model responses, 134,243 input tokens, 7,384 output tokens,
and zero supervisor calls or metered cost. Project wall time was 1,358.37 seconds,
excluding the native preflight. The model's recorded response latency totaled
157.71 seconds; the remaining wall time includes preparation, verification,
integration and control work, and is not a direct measurement of any one phase.

Thirteen project verification invocations completed: seven passed and six
failed. Their guests and the successful preflight guest all stopped. A final
native inventory was empty, and no Python or model process remained. The idle
Windows Sandbox server remained installed. No security setting, execution fence,
model, context limit, resource cap or protected contract changed during the trial.

## Exporter defect found and corrected in v22

The durable report records one published and one rejected integration. The v21
benchmark nevertheless exported `integration_failures=0`: it counted `aborted`
and `failed`, while the integration state machine uses `rejected` for failures.

The v22 exporter counts the actual `rejected` state. A regression constructs a
durable SQLite integration record, builds the real report, and exports metrics
for each integration state. The rejected case failed before the correction;
published and in-progress states correctly remain zero.

A [read-only reanalysis](../logs/m11-v21-metrics-reanalysis-v22-20261025.json) of
the hash-validated original report now returns one integration failure and keeps
acceptance false. It is explicitly historical analysis, not a new live trial.
The original v21 record, summary, reports and evidence remain unchanged.

## Remaining work

The observed quality obstacle is unreliable local implementation and repair under
the current prompt/model/tool configuration. Detailed test errors reached the
worker; guards correctly refused repeated no-op and self-import patches. This
trial does not prove a single general remedy or justify weakening those guards.

Validate any generic repair improvement against these retained failure classes
and a fresh source pin before expanding the comparison matrix. Keep benchmark
solutions and test-specific hints out of trusted prompts. A new source pin needs
its own regression, package and operational evidence; v21 evidence cannot satisfy
those bindings for v22. Do not overwrite the unsuccessful repetition, repeat the
M9 smoke, enable cloud comparisons implicitly, or claim representative success
from the one integrated task. The remaining matrix and release decision are open.
