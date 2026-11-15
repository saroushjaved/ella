# Require current-source finish receipts before completion

M43's final CLI worker declared success after task tests passed on source that
was already known to fail lint. Integration correctly rejected it, but the task
had consumed all three attempts. The worker's failed-finish branch reopened
repair actions without hiding ordinary completion. See the retained M43 outcome
and raw audit diagnosis; no trial was reset or manually repaired.

M44 changes only agents/worker.py in production. The correction hides ordinary
completion when a profile-only finish check has a known failed receipt for the
current source hash. An independent parser guard enforces the same condition.
Profile-only checks are finish_check_ids minus required_check_ids. Ordinary
task-check failure claims retain their established conductor verification/retry
path. The existing forced-check/finish phases and independent final frozen/
integration verification remain authoritative.

Two new regressions fail against M43 and pass after the repair. They verify
that a provider cannot bypass a failed finish check with a completion claim and
that repair remains open until a successful receipt enables completion.
The focused worker/finish/repair/output-limit suite passed41 tests in7.08s.

The first broad implementation (snapshot build/m44-source,4efd2170...) failed
full regression:1209 passed,10 failed, one setup error, one known skip in501.64s.
It changed existing task-verification/retry behavior. The narrowed correction is
source7628232ba0cda0c6a49c133d6e81500c4645b1fefa00b31afaed977e38367b29.
Compatibility validation passed99 tests in148.48s, including every suite affected
by the broad change and both new regressions. No existing tests were modified.
The earlier wheel/probes do not qualify the correction; full qualification remains
pending and no new benchmark has been started. No model, output/context/turn/attempt/call limit,
fixture, write scope, check, permission or cloud authorization changes.
Full/package/native/operational qualification is required before fresh projects.
Application correctness does not establish representative model acceptance or
release completion.
