# V34 Windows long snapshot search

M11 remains in progress. V34 corrects the real Windows ripgrep launch failure
documented in [the preceding diagnostic](m11-v33-linux-diagnostic.md).

The sole production change after V33 is in `context/selector.py`: Windows
snapshots whose paths reach the working-directory limit are searched from the
short drive root using their exact absolute path. Result paths must remain
inside that snapshot and pass the original relative-path validation. The
verified executable, fixed literal arguments, no-shell launch, output/time
limits and before/after physical snapshot validation remain in force.

The original failed exported context now rebuilds. A read-only review replay
admits source and yields a nonempty finding. This does not establish functional
acceptance. Three dedicated tests cover live search beyond the Windows cwd
limit, excluded adjacent source, outside-root output and traversal rejection.

## Final build qualification

- Source SHA256: `c18d906fade99a9fbd03fa64ffc52042286c7b2e7b8f55735fdc223ab4645386`.
- Full regression: 1,112 passed, one known Windows symlink-privilege skip,
  510.87 seconds; `logs/m11-v34-full-20261031.{log,xml}`.
- Dedicated long-path tests: 3 passed in 0.30 seconds;
  `logs/m11-v34-longpaths-20261031.{log,xml}`.
- Offline wheel: `build/m11-wheel-v34-20261031/localforge-0.1.0.dev0-py3-none-any.whl`;
  isolated package inspection passed, 108 Python modules match source.
- Fresh live execution probes: `build/linux-vm/q34-1`; all isolation, network,
  resource, output, tamper, cancellation and recovery probes passed.
- Execution seal: `logs/m11-v34-execution-seal-20261031.json`.

## Fresh project measurement

The staged pipeline uses `build/m34op1` for operational qualification, followed
by `build/m34review1` for a fresh expense CLI trial with one worker, one decoding
slot, local reviewer enabled, supervisor disabled and the existing 900-second
deadline. Its retained journal and summary determine the acceptance result.
The preceding blocked V33 root is not resumed or relabelled as a quality result.

Operational qualification passed all three fixed prerequisites and 94 lifecycle
tests in 112.43 seconds. The fresh project trial completed in 322.19 seconds:
1/5 tasks integrated, ten attempts, 73 local calls, eleven verification failures,
zero integration failures and no missing measurements or cloud calls. Acceptance
failed; this is a regression from the older 2/5 outcome. The long-path crash is
resolved, but code-generation and review reliability remain release blockers.

Both amount and storage reviews were rejected. The amount reviewer recommended
editing protected validation outside write_scope. Storage put a line suffix in
an affected path (`storage.py:25`), violating the path contract. Reviewer source
admission and nonempty findings succeeded, but those findings were not usable.
The export implementation also failed and exhausted repair. Summary integrated;
CLI remained pending behind failed dependencies. Retained worker requests show
failed-check output can be dropped by FIFO history compaction after later reads.

The final live audit passed with an empty container inventory. No model process
remained and all owned verification runs stopped. The dedicated VM intentionally
remains running. Raw summary and artifacts are retained without acceptance claims.

No protected implementation was supplied by the operator. Model/security pins,
actual input/output budgets, turn/retry limits and cloud boundary are unchanged.
