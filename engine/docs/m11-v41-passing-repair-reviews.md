# Preliminary investigation — superseded

The initial removal of the findings minimum was incomplete: the caller consumes
repair guidance and rejects pass verdicts. It was not qualified or used for a
quality trial. See m11-v41-repair-guidance-contract.md for the final fix.

# Passing reviews after a repair

The clean M40 expense run stopped after storage exhausted its allowed attempts.
Its last review said the implementation was correct, but returned a pass verdict
with positive observations as findings. The parser correctly rejected that
contradictory response, leaving storage blocked and the dependent CLI pending.
The background finalizer and local comparison controller correctly refused to
proceed. No model qualification was published and no cloud call was made.

The cause was a controller schema contradiction: when previous-attempt evidence
was present, the reviewer schema unconditionally required at least one finding.
The independent parser requires a passing review to contain zero findings. A
constrained local decoder could therefore never generate a valid passing review
for a repaired task. Scripted providers did not enforce the schema, masking this
unreachable path in ordinary review tests.

M41 removes that unconditional minimum. Bounded repair reasoning, source/session
fences, path scopes, verdict consistency and the independent requirement for an
actionable finding on a repair verdict remain enforced. The only production
change is one removed line in `agents/reviewer.py`; no model/profile, retry,
worker-turn, verification or isolation constraint changes.

The new regression fails on M40 and passes with the fix. The focused reviewer
and provider suite passes48 tests. Full regression and a single bounded local
replay of the retained failing review frame are in progress. The replay dispatches
no generated action and executes no generated code. Old roots remain immutable;
new quality work requires the newly qualified source cohort.
