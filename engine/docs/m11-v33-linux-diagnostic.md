# V33 source-aware local repair diagnostic

M11 remains in progress. This cohort addresses missing implementation source in
repair review, conservative byte accounting that excluded code despite available
model tokens, and repair patches generated without a bounded diagnosis.

See [the design and evidence](m11-v33-context-budget.md). The worker policy is
`worker-v14`. Actual context, output, turn, retry, model, isolation and cloud
boundaries retain their existing limits. Protected project implementations are
not supplied by the operator.

## Qualification

The final full suite passed 1,109 tests with the one known Windows symlink
privilege skip in 509.90 seconds. The final focused suite passed 56 tests in
42.13 seconds. The final wheel passed
isolated package inspection. Fresh live probes in `build/linux-vm/q33-2` passed
isolation, denied network, resource/output limits, descendant cleanup, tamper
rejection, cancellation and recovery.

The initial V33 full run and q33-1 precede the final cancellation correction and
are retained as historical evidence. Final regression evidence belongs to
`logs/m11-v33-full-final-20261031.{log,xml}`, and the installed final wheel is
`build/m11-wheel-v33-final-20261031/localforge-0.1.0.dev0-py3-none-any.whl`.
All 108 packaged Python modules match the final source. The execution seal binds
source `fc064a382c0de7552676950dc9e90811556cf113fea0dfb5b0777f1501b9c572`
and wheel `b9c406db364959b6406504b3a864015eacfebdbf6c09ed3aa44ba5a925326f50`.

An early `build/m33op1` operational-admission attempt correctly refused the old
global execution attestation before the final regression seal was published.
It did not start project inference. The staged final pipeline uses a separate
`build/m33op2` root after sealing the completed regression.

## Project trial

The trial used a fresh `build/m33review1` root, the expense CLI project,
one worker, one decoding slot, local review enabled, supervisor disabled and the
existing 900-second deadline. No accepted result is claimed before the retained
summary and independent check evidence establish it.

The trial was blocked by `execution_failed` on its first local repair, before
reviewer inference. Its initial implementation failed acceptance; no completed
quality result or 2/5 result is attributed to this trial. Read-only reproduction
against the original exported snapshot identified `CreateProcess` WinError 267:
the 274-character snapshot root cannot be used as ripgrep's working directory.
Rebuilding from the shorter worker-input copy succeeds. The complete traceback
is in `logs/m11-v33-context-error2-20261031.log`.

The qualified V33 wheel was independently hash-checked and extracted to
`build/m33-recovery-runtime` for recovery using the same installed source pins.
`logs/m11-v33-interrupted-recovery-20261031.log` confirms the unfinished attempt
was interrupted and its task returned to pending, with no inference. The repeat
recovery was idempotent. Final audit passed with no remaining containers or model
process. The dedicated VM remains running intentionally. The blocked journal is
retained and is not reused for fresh acceptance measurements.

## V34 correction

`context/selector.py` searches long Windows snapshot paths from the short drive
root, passing the exact absolute snapshot as the sole search target. It strips
only the verified root prefix and retains relative-path validation. Normal
snapshot launches, executable identity checks, fixed literal search arguments,
no-shell execution, output/time limits and physical snapshot checks remain.
The original failed context now rebuilds successfully; three focused tests cover
a real long-path search, adjacent files excluded from search, forged outside-root
output and traversal rejection. No architecture or model-cap change is required.
