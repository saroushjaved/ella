# V35 usable repair diagnosis

The V34 project trial completed without the long-path crash but accepted only
1/5 tasks. This is a measured regression, not release acceptance. Its amount
review recommended editing protected tests; its storage review put `:25` in a
repository path. Both were rejected by the independent existing guards.

Reviewer generation now chooses repair scope from the actual session write_scope
and affected paths from verified manifest paths plus declared scope. The parser
and post-generation write-scope guard remain independent. Reviewer-v2 requests
a brief observed failure, concrete cause and correction before its verdict.
The optional bounded reasoning field is audit metadata; ReviewResult, tool
authority, write scopes and execution policy retain their existing contracts.

The prior diagnostic selector kept an early exception and then truncated before
the failing assertion. On the retained amount failure, 120-byte feedback showed
ValueError without `money_cents('12.34') == 1234`. Diagnostic excerpts now retain
the failing assertion beside the observed error, within the same byte limit,
including repeated feedback compaction. Complete hashed output stays intact;
display text remains untrusted and cannot grant authority.

Read-only replay evidence is retained in `build/m35-review-guidance1`,
`build/m35-review-evidence1` and `build/m35-review-diagnosis1`. Constrained path
choices removed invalid output paths; assertion-preserving feedback and a brief
pre-verdict diagnosis made the reviewer identify the actual failed input.
Those replays did not dispatch tools or execute generated code and do not prove
functional acceptance. Worker evidence, prompt, sampling and initial-approach
experiments remain in separate roots. None demonstrated a reliable worker code
repair, so they are not promoted into this production cohort.

Production files changed: agents/reviewer.py, agents/prompts.py,
models/protocol.py and verification/excerpts.py. Dedicated regressions are in
tests/m11/test_repair_diagnosis.py. Actual model, context/output, turn/retry and
isolation limits and the cloud boundary remain fixed. No operator code was
inserted into protected project implementations.
