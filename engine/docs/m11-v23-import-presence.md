# M11 required import presence repair — 2026-10-25

The retained v21 storage repair deleted its production module after a passing
functional check. Its next check ran without that required module and failed
collection. This was permitted because the worker's missing-import creation gate
only tracked modules absent at initial inspection. Existing modules inherited
from a previous attempt were excluded, and deleting a newly created module did
not reactivate the gate either.

The source of this finding is the immutable worker audit at
`build/m21live1/expense_cli/w1-s1-r1-a0/r001/state/projects/8e9320d158fb434da6aa596d43fbb2d6/model-audits/worker-d461e9726ed24ce1ad3c70a9d07095a0.json`.
Its turn-seven request retains the preceding read, passing check, rejected
duplicate deletion and successful single deletion. The original trial and its
[sealed evidence](../logs/m11-v21-live-final-evidence-20261025.json) remain unchanged.

The generic repair tracks exact writable Python import targets from the same
manifest-pinned acceptance tests already inspected by the conductor. Existing
module files and package initializers are included. Namespace packages and
out-of-scope imports do not grant creation authority. Missing targets initially
require creation; a successful broker deletion of any tracked target reactivates
the same one-module creation gate. Read, check, completion and unrelated patch
actions remain unavailable until restoration succeeds. Independent worker
validation rejects a provider that bypasses the generation schema.

Only successful broker patch receipts change tracked presence. Rejected no-op or
self-import patches cannot release the gate. This adds no code template, solution,
new model, larger resource cap, write permission or cloud dependency. The existing
bounded read, source/preimage checks and patch rejection rules remain enforced.

Before the repair, six added regression cases failed and the original eight
import-gate cases passed. The tests cover deletion of inherited and newly created
modules, restoration after a rejected self-import, and attempts to bypass the
reactivated gate. Additional cases cover no-op rejection and scope/namespace
boundaries. [V23 qualification](../logs/m11-v23-qualification-20261025.json)
records 961 regression passes and one known Windows symlink privilege skip,
122 focused passes and 19 final import-presence passes. Scoped lint and compilation,
offline wheel creation and isolated inspection pass. All 99 packaged Python modules
match source. Native preflight, cancellation and recovered ownership pass for both
pinned runtime images, followed by 61 conductor control/recovery regression passes.

This repairs one demonstrated orchestration gap. It does not establish that the
local model can reliably resolve runtime errors, import sorting or repeated
self-import proposals. The retained v21 amount and summary failures received
actionable errors; no missing diagnostic was demonstrated there. Representative
acceptance and the comparison matrix still require fresh live results.
