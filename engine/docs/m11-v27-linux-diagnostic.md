# V27 local diagnostic outcome

The single expense CLI diagnostic completed in 274.62 seconds on 2026-10-26.
It integrated zero of five canonical tasks. Amounts, storage, summary and export
ended blocked; CLI remained pending on those dependencies. The project paused.
This trial does not establish representative acceptance or a quality improvement
over V26.

The fixed configuration used one worker and one decoding slot, with the reviewer
and supervisor disabled and a 900-second deadline. There were 69 local model
calls, 12 attempts, 41 history compactions, eight failed verification batches and
12 passing verification batches. No integration was attempted. All required
measurements were present; container startup totals were 2,213 ms. Supervisor
calls and cloud cost were zero.

Retained failure feedback records four `local reviewer unavailable` failures,
one for each independent task, and eight `WorkerLimitError` failures. The
reviewer-unavailable outcomes are consistent with this diagnostic's explicitly
disabled reviewer. Passing a check alone did not produce an integrated task.
The precise causes of the worker limits require examination of the retained
action sequences and compaction; these counts do not establish that pagination
caused the failures.

The next investigation should trace completion after a passing check and the
handling of an unavailable reviewer, then inspect the eight bounded worker
failures. Any change must remain general and preserve the existing caps, model
pins and protected contracts. A new source cohort needs qualification before
another diagnostic.

The model process exited and all 20 owned verification runs stopped. The final
live audit found no workload containers and passed management health, production
environment selection and current-source benchmark admission. The dedicated VM
remains running. Harness exit 1 records the open release gate; the individual
trial completed normally.

Evidence:

- [Trial summary](../build/m27diag1/summary.json)
- [Failure feedback](../build/m27diag1/expense_cli/w1-s1-r0-a0/r001/state/projects/1df1eb4be02141d4b8995d220ac4f1c5/repair-feedback)
- [Worker audits](../build/m27diag1/expense_cli/w1-s1-r0-a0/r001/state/projects/1df1eb4be02141d4b8995d220ac4f1c5/model-audits)
- [Final executor audit](../logs/m11-v27-post-trial-audit-20261026.json)
- [Current checkpoint](../logs/m11-checkpoint-2026-10-26.json)
