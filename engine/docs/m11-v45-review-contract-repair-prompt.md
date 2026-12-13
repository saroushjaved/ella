# Repair prompt: contain invalid reviewer paths before qualification

You are working in `D:\003-Work\007-Agentic_Handler`. Fix the one confirmed
error-handling defect below. Implement it, run deterministic local tests, update
the handoff, and stop. Do not start inference, benchmark trials, VM installation,
package/native/operational qualification, promotion, comparisons or cloud calls.

## Read first and preserve existing work

1. Inspect `git status --short`. The implementation is largely untracked.
   Preserve existing work and historical artifacts; do not reset or clean.
2. Read `implementation.md`, the current M45 entries in `progress.md`,
   `docs/m11-v45-repair-guidance.md`, the M11 section of
   `docs/localforge-approved-plan.md`, and the Linux execution amendment.
3. Read the audit probes and their retained failure evidence:
   - `logs/test_m45_audit_contract_20261102.py`
   - `logs/m11-v45-audit-contract-20261102.log`
   - `logs/m11-v45-audit-contract-20261102.xml`

The audited production source identity is
`5fc7d43d5fede29bcbc73cf603d6adb22a21fc136f1ef60d90dad54bc29e2a11`.
Its recorded full regression passed 1,236 tests with one known Windows
symlink-privilege skip in 542.74s. The audit verified the source identity and
recorded file/artifact hashes. That suite did not cover this new negative case.
The audit changed no production code or existing regression tests.

## Confirmed defect

In `src/localforge/agents/reviewer.py`, the new diagnostic finding check around
lines 167–170 calls `path_is_within_scope()` on model-supplied `affected_paths`.
That helper applies Windows path policy and can raise `PathSecurityError`.
The ordinary domain `RelativePath` parser permits some strings rejected by that
policy, including `src/aux.py`, `src/bad?.py`, and `src/library.py `.

A scripted provider can ignore the generation schema and return:

```json
{
  "schema_version": 1,
  "action": "review",
  "verdict": "repair",
  "reasoning": "Correct the caller.",
  "confidence": 1.0,
  "recommended_repair_scope": ["src/app.py"],
  "findings": [{
    "severity": "high",
    "description": "src/app.py: correct the caller.",
    "affected_paths": ["src/aux.py", "src/app.py"]
  }]
}
```

The recommended scope and writable caller are valid, but the first affected
path causes `PathSecurityError`. The review audit marks it rejected and then
re-raises that exception. `Conductor.run_one()` handles reviewer failures using
`except InferenceError` around lines 315–323. `PathSecurityError` is a
`RepositoryError`, not an `InferenceError`, so it escapes the normal settlement
path.

The audit reproduced three direct reviewer failures and one conductor failure:
**4 failed, exit 1, 4.54s**. The conductor probe observed:

```text
escaped_exception = PathSecurityError
attempt_status = running
task_status = active
worker_count = 2
```

This is an orchestration/error-classification defect. The invalid path did not
grant write access. It must be handled as rejected model output, using the
existing reviewer-failure settlement path.

## Small production change

Keep the production change in `src/localforge/agents/reviewer.py` unless a
specific test demonstrates another necessary edit.

1. Keep path validation authoritative when a provider ignores its schema.
   Use the existing `validate_relative_path` / `path_is_within_scope` helpers;
   do not implement a weaker path validator.
2. Validate model-supplied recommended paths and diagnostic finding paths
   inside the review-admission `try` block. For diagnostic findings, validate
   all affected path strings before the `any(...)` connectivity check so a
   valid early match does not hide a malformed later path.
3. Catch `PathSecurityError` from those model-path validations and raise
   `ActionValidationError` with a fixed bounded message, preserving the cause.
   Ensure this conversion happens before the existing `_failed_audit` handler
   records the failure, so the audit's `error_class` is `ActionValidationError`.
4. Do not catch arbitrary `LocalForgeError` / `RepositoryError` broadly in the
   conductor. Genuine filesystem/integrity failures must retain their existing
   handling. Do not treat a rejected review as a successful repair review.
5. Keep legitimate read-only dependency paths legal in `affected_paths`.
   Path syntax validity is separate from edit permission. A finding may name
   both `src/library.py` and the writable `src/caller.py`.
6. Preserve nonempty diagnostic scope, finding-to-target connectivity, exact
   target handoff, 120/80/40/16-byte excerpts, hashes, omission markers, and
   UNTRUSTED labeling. Keep ordinary pass reviews and historical records
   compatible. Do not globally modify ReviewAction/ReviewResult schemas.

No prompt text needs to change for this defect. Keep worker-v16/reviewer-v3
and the 2,995-byte worker prompt unless a concrete requirement forces an edit.
The unchanged prompt cap remains strictly less than 3,000 bytes. Preserve the
tool guide and trust-boundary instructions.

## Tests to add before fixing production

Add permanent regressions under `tests/m11/` using the retained audit probes as
a starting point. Do not overwrite the audit files or weaken existing tests.
Run the new regressions against unchanged production first and retain their
failures under fresh names.

- With `ScriptedInferenceProvider`, supply a valid writable scope and a finding
  containing each of `src/aux.py`, `src/bad?.py`, and `src/library.py ` before a
  valid caller. Expect `ActionValidationError`, rejected audit,
  `error_class == 'ActionValidationError'`, exactly one reviewer request, and
  no accepted ReviewResult.
- Place the malformed path after a valid caller and in a later finding. It
  must still be rejected; short-circuit iteration must not hide it.
- Cover a malformed `recommended_repair_scope` value that passes the domain
  parser but fails Windows path policy. It must enter the same review-contract
  rejection path. Continue rejecting well-formed out-of-scope targets.
- Retain acceptance of a finding mentioning a valid read-only dependency and
  an authorized caller, with file and directory scopes.
- Adapt the retained conductor probe so two ordinary failed attempts lead to
  a diagnostic review with the invalid path. The third `run_one()` call must
  return through the normal rejection path without escaping a path exception.
  Assert that the review attempt is FAILED, the task is not left ACTIVE, the
  existing failure classification is retained, and no third worker or extra
  reviewer call runs. Do not increase/reset attempt counts to make this pass.
- Keep ordinary non-diagnostic pass reviews with empty findings/scope valid,
  and preserve existing legacy feedback behavior.

Run the focused suites below plus the new regression file, with a fresh
`--basetemp`, log and JUnit XML. The previous task needed execution outside the
Windows sandbox for pytest temporary-directory access; distinguish that setup
limitation from test assertion failures if it recurs.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/m5/test_reviewer_planner.py tests/m11/test_repair_diagnosis.py tests/m11/test_repaired_review_pass.py tests/m11/test_repair_context.py tests/m11/test_repair_source_context.py tests/m11/test_actionable_repair.py tests/m11/test_worker_tool_guide.py tests/m11/test_noop_patch.py tests/m11/test_finish_admission.py tests/m11/test_finish_profile_checks.py tests/m11/test_truncated_response_recovery.py tests/m11/test_retry_exhaustion.py
```

After focused tests pass, run the full existing regression suite once on final
source, with fresh log/XML/temp names. Record commands, exit codes, counts,
durations and hashes. Preserve all failures and setup-limited runs.

## Scope and completion

Keep the corrected M44 finish guard, M42 output-limit recovery, source/check
receipt bindings, checkpoint lineage, broker validation, independent frozen
checks and integration checks intact. Do not modify generated benchmark apps,
protected validation tests, task write scopes, models, context/output limits,
32-turn limit, three-attempt policy, repeated-tool-error limit, quotas,
permissions or cloud boundary.

`WorkerLimitError`-only failure fingerprints are a documented, separate follow-up.
Do not expand this fix into telemetry work or persist arbitrary exception text.

Update the active handoff with the defect, changed files and actual test results;
M11 remains in progress. Do not claim live model improvement. The new source
will still require its own snapshot, inspected wheel, native execution and
operational qualification before a separately authorized fresh benchmark.
Retain old M44 seals, controller hash and trial roots unchanged.

Stop after implementation, deterministic tests and handoff.
