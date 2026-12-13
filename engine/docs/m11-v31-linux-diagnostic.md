# V31 local diagnostic outcome

The 2026-10-29 expense diagnostic integrated summary and CSV export (2/5) in
188.48 seconds. Amounts and storage blocked; CLI remained pending. Acceptance
failed. It used the existing one worker/slot, 900-second deadline, disabled
reviewer/supervisor and unchanged model and limits.

There were 39 local model calls, six attempts, 24 compactions, four verification
failures, zero integration failures, and 2,469 ms summed container startup.
All required measurements were present; no cloud calls or cost occurred.
V30's individual diagnostic also integrated 2/5, with 26 calls in 152.48s.
No acceptance or efficiency improvement is claimed from these single trials.

Both integrated workers now ran their task check, compileall and Ruff before
completion. Independent frozen-source/integration checks also passed. Thus the
new finish sequence is exercised in real execution. It does not fix incorrect
implementations: storage failed rows() with a dictionary-conversion TypeError,
then repeated read_file calls with a stale expected_sha256. Its repair repeated
stale reads/status. In the retained last first-attempt read, expected file hash
`024de224cd7f8517ca472be15f5d1b110f4539c494505c77c4b471b317581b84`
differs from actual worker-file hash
`de5c24c2ad6e7539819818521aeaafd8f157c49bc9addcb31ab73a054af26fa5`.
The request and tool source hashes match; this is stale file-preimage evidence,
not an unbound tool source or broker safety failure. The generation schema
already has the verified file hashes for patching but does not bind read hashes
to the chosen file. This is the next demonstrated general generation issue.

Amounts again produced an output-limit/protocol failure; no partial code was
accepted. A later review-repair stage was unavailable because the reviewer was
explicitly disabled. The existing caps and failure limits stayed intact.

Final audit passed management health, current-source benchmark admission and
empty containers. The model exited, all owned runs stopped, and no reducer
shutdown warning occurred. The dedicated VM remains running. Harness exit1
records the open release gate; M11 remains in progress.

Qualification: full1095pass/one known skip/502.07s, focused32 plus repair33
passed, all108 packaged modules match source, q31-3 live probes passed, and
operational94 passed in112.48s. Prior failed/interrupted host runs remain
separate and do not attest this source cohort.

Evidence: [summary](../build/m31diag1/summary.json),
[audits](../build/m31diag1/expense_cli/w1-s1-r0-a0/r001/state/projects/2fce3b937d9a452599e81e79284f4d15/model-audits),
[feedback](../build/m31diag1/expense_cli/w1-s1-r0-a0/r001/state/projects/2fce3b937d9a452599e81e79284f4d15/repair-feedback),
[harness log](../logs/m11-v31-diagnostic-20261029.log),
[final audit](../logs/m11-v31-post-trial-audit-20261029.json).
