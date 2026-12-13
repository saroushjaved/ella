# V35 reviewer paths and failing-case evidence

This cohort implements [the bounded diagnosis corrections](m11-v35-repair-diagnosis.md).
The worker prompt, sampling, pinned model, actual context/output/turn/retry caps
and cloud boundary remain unchanged. Reviewer-v2 adds a bounded diagnosis and
valid session-derived path choices. Diagnostic excerpts retain a failing
assertion with the observed error through later feedback compaction.

## Qualification

Full regression passed 1,123 tests with the one known Windows symlink-privilege
skip in 514.85 seconds. Focused reviewer/feedback checks passed 60 tests in
40.45 seconds; the deprecated test-only instance field lookup was subsequently
corrected before the full run. The offline wheel passed isolated inspection,
all 108 Python modules match source, and q35-1 passed live isolation, denied
network, resources, output, tamper, cancellation and recovery probes.

Evidence: `logs/m11-v35-full-20261031.{log,xml}`,
`logs/m11-v35-focused-20261031.{log,xml}`,
`logs/m11-v35-execution-seal-20261031.json`,
`build/m11-wheel-v35-20261031/localforge-0.1.0.dev0-py3-none-any.whl` and
`build/linux-vm/q35-1/qualification.json`.

## Fresh acceptance trial

The staged pipeline qualifies operations in `build/m35op1`, then measures a
fresh expense CLI in `build/m35review1`, with one worker, one decoding slot,
local review enabled, supervisor disabled and the existing 900-second deadline.
No quality acceptance is claimed before its retained results and check evidence
establish it. Prior failed and blocked roots remain untouched.

Operational qualification passed all three fixed prerequisites and 94 tests in
111.27 seconds. The fresh trial completed in 329.13 seconds: 1/5 integrated,
ten attempts, 87 local calls, ten verification failures, zero integration
failures, no missing measurements and zero cloud calls. Summary integrated;
amounts, storage and export blocked; CLI remained pending behind dependencies.
Acceptance failed. The result does not improve the V34 outcome.

All three repair reviews were accepted with valid scoped paths. The amount
review's context included `money_cents('12.34') == 1234` with ValueError, yet its
diagnosis focused on negative and nonfinite inputs. Review parsing and evidence
delivery now work; the local model's diagnosis and code repair remain unreliable.
No further worker prompt, decoding or hypothetical patch-mode experiments are
promoted based on this trial.

Final live audit passed with no remaining containers. All owned verification
runs stopped and no model process remained; the dedicated VM intentionally stays
running. The diagnostic's exact summary is frozen independently of the suite's
mutable derived summary so the same qualified suite may gain additional trials.
