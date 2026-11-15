## Exact next action

M41 active work supersedes older handoffs. The clean M40 expense run FAILED
acceptance: storage exhausted its three allowed attempts, leaving3/5 integrated
and CLI pending. Both automatic finalization and comparison controllers stopped
correctly; no model qualification was published. Raw result/snapshot retained at
logs/m11-v40-failed-clean-result-20261101.json and
logs/m11-v40-failed-clean-state-20261101.sqlite3. Older accepted M39 and interrupted-
then-recovered M40 projects remain historical; do not relabel this failed run.

A caller/schema contract bug is confirmed: diagnostic review at REVIEW_REPAIR
accepts only REPAIR in the conductor, but its generation schema allowed PASS and
ESCALATE. The actual model chose PASS with positive findings and was rejected
before the final repair worker ran. M41 now binds diagnostic verdict to REPAIR,
retains findings>=1 and independently rejects a provider that ignores that bound.
Only agents/reviewer.py changes; all model/context/scope/check/isolation and
32-turn/three-attempt/512-completion limits remain unchanged.

Final source344a798f301864d4c3314848fa8e5718de62d57a0ddc9b8d7b5e061494290bca.
Two corrected regressions fail against frozen M40;49 focused tests passed/1.59s.
The final native retained-frame replay (build/m41-review-probe4/result.json)
returned a valid REPAIR with one finding in30.66s, one local call/no cloud, no
model actions dispatched or code executed. A preliminary patch removing the
finding minimum was incomplete and NOT qualified; its suite was stopped. Keep
its wheel/q41-1/probes separate from final evidence. Final fix details are in
docs/m11-v41-repair-guidance-contract.md; the older passing-repair note is superseded.

Final full regression session85033 CLOSED:1217 passed/one known skip,512.08s.
Final q41-2 native probes passed; final wheel111 modules byte-match current
source and build/m41-final-source. All94 m41op1 operational tests passed/109.97s,
final executor audit passed and the exact qualification is sealed at
logs/m11-v41-qualification-20261101.json SHA
59b24821a00a6e30e4461430876412c573b33fdf0b7648831ec8b3872dfde3de.
All preliminary/final test/native/operational exec sessions are CLOSED.

ACTIVE hidden worker PID28840, root build/m41candidate1,
metadata qualification-process.json. Logs logs/m11-v41-local-20261101T112406994Z.{log,err.log}.
Hidden finalizer PID11676 (finalization-process.json) waits for all nine real,
fully measured successes before publishing any model qualification. Hidden local
comparison controller PID19508 (comparison-process.json) then reuses those nine
and runs the remaining27 local comparisons. They retain7200 seconds and512 local
calls per project, one model slot, original task/turn/check/isolation limits,
and zero cloud calls. Status files are
logs/m11-v41-finalization-status-20261101.json and
logs/m11-v41-local-comparison-status-20261101.json. Inspect all process metadata,
status and trial journals before restarting; no M40 process should be resumed.
This is the final repair-guidance patch, NOT the preliminary empty-findings patch.
Model promotion and the full release gate remain open pending actual outcomes.

No new cloud calls authorized. Preserve the V36 UNKNOWN reservation/no-resend
fence. Approved model/profile authorization remains in
logs/m11-m39-profile-authorization-20261101.json. Original plan/pins remain intact.
Earlier detailed progress is archived at docs/history/progress-m40-background-through-20261101.md.
