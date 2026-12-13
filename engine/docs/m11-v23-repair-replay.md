# M11 repair prompt replay — 2026-10-25

Eight local model calls compared the original worker policy with an additional
general repair instruction on four retained v21 request frames. The added text
asked the worker to change the failing implementation, preserve useful definitions,
avoid unchanged or self-importing replacements, and keep completion check IDs
unique. It supplied no implementation, benchmark answer or task-specific hint.

The same qualified Qwen model, one slot, temperature zero, input cap 2816 and
output cap 1024 were used. The normal local tokenizer/history admission path
applied separately to each request. Each variant retained the same number of
history pairs for its case; the added instruction cost 78 input tokens.
Raw source-bound request/response pairs and their hashes are retained in
`build/m23-replay1`, with a [summary](../build/m23-replay1/summary.json).

| Retained failure frame | Original policy | Added general guidance |
| --- | --- | --- |
| Runtime error followed by unchanged patch | Repeated unchanged replacement | Repeated unchanged replacement |
| Rejected self-importing module creation | Repeated self-import | Repeated self-import |
| Required module deleted during repair | Requested another check | Requested another check |
| Completion with duplicate check IDs | Invalid completion | Invalid completion |

These are structural observations of single next actions, not functional test
results or a benchmark repetition. No generated code was executed, no generated
tool action was dispatched and no repository source was mutated. The frames use
their historical v21 schema, including the deletion gap. The new v23 guard rejects
that missing-module check independently in the passing worker regression.

The sampled extra guidance produced no structural improvement and is not promoted
to the production prompt. This small deterministic replay does not establish that
all prompt changes are ineffective, or measure eventual repair success. Its
negative result also does not invalidate the separately qualified
[import-presence guard](m11-v23-import-presence.md).

The model server stopped after all eight calls. There were zero cloud calls.
[Replay evidence](../logs/m11-v23-repair-replay-evidence-20261025.json) binds raw
artifacts, the diagnostic helper, source qualification and final process checks.
The next investigation should test a general change to repair generation against
these retained frames before spending another full representative repetition.
Duplicate completion IDs remain an independently reproduced generation/validation
mismatch; no validator has been relaxed to accept them.
