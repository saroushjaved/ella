# V28 local diagnostic outcome

The single expense CLI diagnostic finished on 2026-10-27 Asia/Karachi in 197.92
seconds. Summary and CSV export integrated, for two of five canonical tasks.
Amounts and storage ended blocked; CLI remained pending on their completion.
The project paused and overall acceptance failed.

The fixed configuration used one worker, one decoding slot, a 900-second
deadline and disabled reviewer/supervisor. The trial made 44 local model calls
over eight attempts, with 23 history compactions, six failed verification
batches, no integration failures and all required measurements present.
Container startup totals were 1,968 ms. Supervisor calls and cloud cost were zero.

Both successful worker audits show a passing task check followed immediately by
the validated completion-only action. Frozen-source verification and protected
integration then passed. V27's one diagnostic integrated zero tasks using 69
calls and 12 attempts. These are individual observations; reproducible acceptance
and the comparison matrix remain open.

The retained feedback records four `WorkerLimitError` failures and two
`local reviewer unavailable` failures. The latter occurred at the explicitly
disabled review-repair stage. Amounts first failed with an `AttributeError` on
`float.is_nan`; its local repair failed to raise a required `ValueError`. Both
attempts then repeated unchanged replacement patches until the existing limit
stopped them. Storage introduced an unavailable `sqlalchemy` import, repeated
policy-rejected patches and failing checks; its repair later repeated reads.
These are the next evidence-backed quality issues to inspect. No dependencies,
protected contracts, model pins or limits were changed to rescue the trial.

All 12 owned verification runs stopped, the local model exited, and the final
live audit passed health, current-source benchmark admission and an empty
workload inventory. The dedicated VM remains running. Harness exit 1 records
the open release gate; the individual diagnostic completed normally.

Validation for this cohort passed 1,078 full regression tests with the existing
symlink-privilege skip, 100 focused tests, three conductor verification tests and
94 operational tests. All 108 packaged Python modules match the installed wheel
and current source. The original approved plan remains unchanged.

Evidence:

- [Diagnostic summary](../build/m28diag1/summary.json)
- [Worker audits](../build/m28diag1/expense_cli/w1-s1-r0-a0/r001/state/projects/c0a80b50abf847f0b3984c8a1186193b/model-audits)
- [Failure feedback](../build/m28diag1/expense_cli/w1-s1-r0-a0/r001/state/projects/c0a80b50abf847f0b3984c8a1186193b/repair-feedback)
- [Final live audit](../logs/m11-v28-post-trial-audit-20261026.json)
- [Checkpoint](../logs/m11-checkpoint-2026-10-26.json)
