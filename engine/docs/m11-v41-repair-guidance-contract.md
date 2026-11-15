# Bind diagnostic reviews to the repair-guidance contract

M40's clean expense repetition failed with storage blocked after three attempts.
The final attempt requests a diagnosis and bounded repair before running its
worker. The reviewer returned a pass verdict with positive findings, which the
parser correctly rejected. The schema allowed pass, repair and escalate, even
though the conductor consumes only repair at this stage.

M41 binds the diagnostic review verdict to `repair` in its generation schema.
The existing minimum of one actionable finding, bounded reasoning and scoped
paths remain intact. An independent parser-side guard rejects a provider that
ignores the verdict constraint; the conductor retains its own check. Ordinary
reviews without prior-attempt evidence keep their existing verdict choices.
Only `agents/reviewer.py` changes. No model, context, retry, worker-turn,
verification or isolation limit changes.

The two new regressions fail against frozen M40; 49 focused reviewer/provider
tests pass on the final source. A preliminary patch that merely allowed empty
findings was rejected after tracing the caller. Its incomplete test run was
stopped and retained as preliminary evidence, and no quality trial used it.

Final source: `344a798f301864d4c3314848fa8e5718de62d57a0ddc9b8d7b5e061494290bca`.
Full regression passed1,217 tests with one known Windows symlink skip (512.08s).
The final retained-frame local replay produced valid repair guidance with one
finding in30.66s; no action was dispatched. Final q41-2 native isolation, tamper,
cancellation and recovery probes passed. All94 source/settings-bound operational checks passed (109.97s), and the final
read-only executor audit passed before new real project trials. Model/project
quality is still unproven at this source; this qualifies the application fix.
Existing failed roots and their raw evidence remain unchanged. Model promotion
and release remain gated on genuine clean qualification outcomes.
