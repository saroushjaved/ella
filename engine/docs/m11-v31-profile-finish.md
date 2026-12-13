# V31 profile checks before finish

V30 storage passed its task check and was immediately forced to complete by the
source-bound finish step. The generated file then failed protected integration
Ruff. Syntax and lint were available as optional tools, but the finish schema
removed that choice as soon as task checks passed.

The conductor now supplies its existing approved task/syntax/lint IDs as finish
checks. After task checks pass, the worker schema selects each still-pending
profile check before completion. An independent worker-side validation rejects
a provider that ignores this narrowed schema before dispatch. No new command
or tool authority is granted.

A failed profile check returns the worker to normal repair actions; it does not
force an unchanged failing check loop. Source changes invalidate the prior pass
and failure bindings. After task checks pass again, stale profile checks are
selected again. Successful checks all bound to current source activate the
existing completion-only step. Frozen-source and integration verification
remain independent. Direct worker sessions default to no extra finish checks.

Generic worker policy v12 describes this sequence and repair after failure.
The pinned local model, context/output limits, retry caps and fixtures remain
unchanged. Amount-generation degeneration is still a separate quality issue;
no benchmark implementation is injected.

Focused validation passed 41 tests in 13.00 seconds. The first focused run
exposed a stale-source retry expectation and an old scripted conductor sequence;
both were corrected, with final evidence in
`logs/m11-v31-focused2-20261029.{log,xml}`. Source changes are in worker.py,
prompts.py and conductor/service.py; focused tests include
test_finish_profile_checks.py and the real conductor inspection regression.
Qualification and diagnostic results are recorded in the V31 checkpoint.

Review additionally hardened rejected check requests: malformed arguments do
not escape through missing-key errors, and rejection invalidates an earlier
pass for that command. The preliminary full regression was interrupted and its
source cohort retained at q31-1. Final-source regression/package/probes use
`full-final`, `wheel-v31-final` and q31-2; 38 focused final-source tests passed
in 2.51 seconds, in addition to the preceding 41-case conductor/finish run.

The full run exposed older scripted cumulative/reviewer/integration tests that
completed immediately after a task check. Their successful sequences now request
the approved profile checks; independent frozen/integration failure stages move
after those extra worker checks. Isolation, lineage and recovery assertions are
retained. Updated focused32 and cumulative/reviewer33 tests passed (31.54s and
109.62s). The prompt stays within the existing 3,000-byte regression budget.
Final qualification uses q31-3, the `wheel-v31-qualified` package, and
`logs/m11-v31-full-pass-20261029.{log,xml}`. Earlier failed/interrupted runs
remain at their original paths and do not attest the final cohort.

Final full regression passed 1,095 tests with one known Windows symlink skip in
502.07 seconds. All 108 packaged modules match the tested source; q31-3 live
isolation/resource/tamper/cancellation/recovery probes passed. Operational and
diagnostic evidence is recorded separately after collection.
