# Recover within existing limits after truncated local output

The M41 clean expense repetition integrated amounts, storage, summary and export
on their first attempts. CLI generated an invalid implementation, then its next
patch response hit the unchanged2048-token output cap. The partial response was
correctly rejected before parsing or tool execution. However, its generic
ActionValidationError became PROTOCOL, which forbids local retry. CLI stopped
after one attempt, leaving two already-authorized attempts unused.

M42 gives this specific provider finish condition a WorkerOutputLimitError,
derived from WorkerLimitError. Existing conductor policy classifies it as an
implementation limit and preserves accepted checkpoint work for its ordinary
bounded repair path. Other malformed actions, scope violations and source/session
fence violations remain protocol failures. No partial action is parsed or applied.
The output cap,32 worker turns, three attempts and512 local completions per
qualification project remain unchanged. No cloud calls are authorized.

The end-to-end regression creates an accepted change, receives truncated JSON,
checks that the first attempt fails safely with a pending task and unchanged
checkpoint, then completes an ordinary second attempt through verification and
integration. Existing worker, cumulative repair, scope-fencing and retry-exhaustion
tests pass:33 tests in82.54s. Full regression passed1,218 tests with one known Windows symlink skip in512.97s.
All111 packaged modules are covered by the exact-source package/native seal,
and fresh q42-1 isolation, tamper, cancellation and recovery probes passed.
All94 source/settings-bound operational checks passed (111.25s), and the final
executor audit passed. The next gate is actual clean project acceptance. No clean quality success or model promotion is claimed at this source.

Frozen source: `68baedd7efaff7467d5a9c39a7031d21c3ea35ceaf5c86099a29a837bf36a2d2`.
Only `errors.py` and `agents/worker.py` change in production. M41's raw failed
result and SQLite snapshot remain in `logs/m11-v41-failed-clean-*`.
