# V29 local diagnostic outcome

The single expense CLI diagnostic completed on 2026-10-28 Asia/Karachi in
197.03 seconds. CSV export integrated (1/5 canonical tasks). Amounts, storage
and summary blocked; CLI remained pending on dependencies. Acceptance failed.
This one observation does not establish a quality improvement over V28's 2/5.

The trial retained one worker, one decoding slot, a 900-second deadline and
disabled reviewer/supervisor. It made 47 local model calls over ten attempts,
with 22 history compactions, four verification failures, no integration
failures and all required measurements present. Container startup totaled
1,013 ms. Cloud calls and cloud cost were zero.

Amounts initially used nonexistent float methods and repeated unchanged
patches; repair repeated reads without changing source. Storage introduced the
unavailable sqlalchemy import and repeatedly tried to create the existing
module. The new sanitized feedback was delivered on each rejection, including
instructions to read the file and use an update with its exact preimage hash.
The worker still repeated those creates and later reads. Summary repeatedly
copied a self-importing test into the new module and was rejected. The export
worker repaired a failed check, then finished immediately after a pass using
the retained V28 completion step. Frozen and integration checks passed.

Feedback contains six WorkerLimitError failures and three reviewer-unavailable
failures at the explicitly disabled review-repair stage. No check, dependency,
task implementation, model pin or retry limit was changed to rescue the trial.

The harness also logged `Task was destroyed but it is pending!` for
`Conductor._reducer_loop` waiting at `service.py:164`. The reducer is created
as a background task and loops on its queue. This warning needs a lifecycle
investigation before further diagnostics; it is distinct from container or
model cleanup. Its presence is retained, not treated as successful shutdown.

All seven owned verification runs stopped, the model exited, and the final
read-only audit passed management health, current-source benchmark admission
and an empty container inventory. The dedicated VM intentionally remains
running. Harness exit 1 reflects the open release gate. M11 remains in progress.

V29 host regression passed 1,083 tests with one known symlink privilege skip;
42 focused tests, all 108 packaged module comparisons, fresh q29-1 live
execution probes, three fixed dependency probes and 94 operational tests passed.

Evidence:

- [Summary](../build/m29diag1/summary.json)
- [Worker audits](../build/m29diag1/expense_cli/w1-s1-r0-a0/r001/state/projects/9d0535ad9e9641ee916d6e2672e3f3ce/model-audits)
- [Failure feedback](../build/m29diag1/expense_cli/w1-s1-r0-a0/r001/state/projects/9d0535ad9e9641ee916d6e2672e3f3ce/repair-feedback)
- [Harness log](../logs/m11-v29-diagnostic-20261028.log)
- [Final audit](../logs/m11-v29-post-trial-audit-20261028.json)
- [Current checkpoint](../logs/m11-checkpoint-2026-10-26.json)
