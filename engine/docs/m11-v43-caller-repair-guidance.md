# General guidance for caller-local repair

M42's expense project passed, but its URL shortener repository task exhausted
all three attempts. The generated caller used a dependency symbol that did not
exist. Retained actions proposed changing that dependency while the actual
scoped patch repeated the caller's existing contents. The broker correctly
rejected unchanged replacements; the final worker incorrectly called that a
hash mismatch. The exact failure and immutable state are retained in
`m11-v42-url-failure-diagnosis.md` and its linked evidence.

M43 changes only `agents/prompts.py` and `tools/executor.py` in production.
Worker prompt version15 instructs the worker to repair callers within write_scope
using existing dependency APIs. The unchanged-patch feedback explicitly distinguishes unchanged content
from stale hashes and requires a replacement addressing the failing check.
These instructions contain no benchmark names, implementations or task-specific
solutions. The broker, parser and permissions remain authoritative. No schemas,
retry counts, turn/context/output/call limits, model pins or fixtures change.

This is a guidance experiment, not a claim of a repaired model or successful
project. Its real value must be assessed through fresh ordinary isolated
projects at the same limits. M42's successful expense trial cannot qualify this
new source. No cloud calls are authorized.

Frozen source:
`fa1c2352382560ecd04f1f6231c4902e137b56348375b8cf27eae19ba23ec1ed`.
The independent snapshot is `build/m43-final2-source`; M42 artifacts remain unchanged.
The preliminary source passed57 focused tests, but full regression correctly
failed the unchanged3,000-byte system-prompt guard (1,217 passed, one known skip,
one failure in531.86s). Its snapshot, wheel, logs and q43-1 probes remain retained.
The final wording is2,987 bytes and the existing guide/policy tests pass. No
prompt cap was raised and no test changed. Final focused59 passed in81.95s. The final wheel passed isolated inspection
and q43-2 native probes passed. Final full regression passed1,218 tests with one known Windows symlink-privilege
skip in528.03s. The exact execution seal confirms all111 wheel modules match
the final tested source. The first operational root used900s and its settings mismatch was rejected
by the pre-trial audit. Its evidence remains retained. Final m43op2 matches the
approved7,200s cohort: all94 operational tests passed in111.33s, three native
prerequisites passed, and the final read-only health/identity/empty-container
audit passed. The application cohort is qualified for bounded local inference;
model quality and promotion remain unproven. Three retained
failure frames will then be replayed without tool dispatch as an early quality
observation; neither changed text nor a replay establishes project acceptance.

The approved VM was found off and resumed through the identity-bound
administrator helper. Its pre-change read-only health and empty-container audit
passed with the actual9B qualification settings. No network or resources were
changed. Model promotion and the M11 release gate remain open.
