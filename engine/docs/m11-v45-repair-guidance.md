# M45 bounded repair guidance (2026-11-02 Asia/Karachi)

M11 remains in_progress. This is a general orchestration/prompt fix, with
deterministic local validation only. Improved live model success is unverified.

## Corrected M44 evidence

Read `logs/m11-v44-corrected-pipeline-status.json`, its local-trials log,
`build/m44corrected1/summary.json`, both retained trial records, and the corrected
full regression log. Controller stage is `trials_finished`; source identity is
`7628232ba0cda0c6a49c133d6e81500c4645b1fefa00b31afaed977e38367b29`.
The M44 full suite passed 1,220 tests with one known Windows symlink-privilege
skip in 527.50 seconds.

| Trial | Acceptance | Tasks | Attempts | Local calls | Seconds |
| --- | --- | --- | --- | --- | --- |
| expense_cli | pass | 5/5 | 8 | 122 | 2383.53 |
| url_shortener | fail | 6/10 | 10 | 125 | 2791.14 |

URL shortener recorded 15 verification failures, zero integration failures,
zero malformed/truncated output rate, and no supervisor calls. Repository's
three attempts exhausted; three dependent tasks remained pending, followed by
`project_blocked` / `no_safe_ready_task`. Release gate remains false. A single
successful trial does not establish reproducibility or completion. The retained
controller cleanup audit precedes the trials; no post-trial live cleanup audit
was established in this work.

SQLite was opened using the resolved file URI with `?mode=ro`. Relevant attempt
rows and events 791, 1018, 1084, 1130 and 1191 confirm different generated source
failures: SQL syntax, parameter placeholders, invalid integer conversion base,
then unavailable dependency import. Their referenced stdout artifacts were read.
Retained worker audits omit 5, 22 and 4 exchanges respectively and cannot be
treated as complete histories. Audit admission (`accepted`) does not imply tool
success: retained repeated patches have `tool_result.ok=false`.

The diagnostic review admitted an empty recommended scope while diagnosing an
unavailable symbol in a read-only dependency. Its reasoning proposed extending
that dependency; the third worker repeated unchanged replacements without a new
repair/check. A cursor closed before fetch is a visible latent source defect,
not an observed later check result. Fixing the import alone cannot establish
acceptance. Generated applications and their protected validations were untouched.

All three failure records contain only `WorkerLimitError` and consequently the
same fingerprint. This loses the specific bounded-stop reason; it does not mean
the source errors were identical. A typed termination-reason change remains a
separate follow-up; arbitrary exception strings are not newly persisted here.

## Implementation

- `src/localforge/agents/reviewer.py`: only diagnostic admission requires an
  explicit nonempty repair scope in generation and independently after parsing,
  plus a finding path within that scope using the existing path-policy helper.
  Out-of-scope recommendations remain rejected; read-only dependency paths can
  coexist with a writable caller in affected paths. Rejected contracts keep the
  existing rejected audit/error behavior, without retries.
- `src/localforge/agents/prompts.py`: reviewer-v3 requests writable target and
  correction first, treats dependencies as read-only contracts, and directs
  caller-local corrections. Worker-v16 distinguishes missing modules from missing
  symbols and requires content changes. Policy plus unchanged tool guide is
  2,995 UTF-8 bytes, strictly below the unchanged 3,000-byte limit.
- `src/localforge/conductor/feedback.py` and its narrow `service.py` call: select
  the first finding connected to a validated recommended target, forward one
  exact target as structured metadata, preserve it through 80/40/16-byte excerpt
  compaction, and retain review/evidence hashes and accurate omission flags.
  Description display stays capped at 120 bytes; no path is byte-truncated.
  One target uses the existing RelativePath bound (4,096 characters). If exact
  metadata cannot fit, unchanged context admission fails closed; budgets do not
  grow. The session supplies authority; this metadata is UNTRUSTED guidance.
- `tests/m11/test_actionable_repair.py`: new admission, scope, selection,
  multibyte compaction, omission/hash, legacy/pass compatibility and complete
  scripted conductor repair tests. A synthetic read-only `src/library.py`
  supplies an API; only `src/caller.py` changes. Fake checks and providers run
  through finish, frozen verification and integration. This proves plumbing,
  not model capability or actual generated-code correctness.

No persisted domain schema was changed. Free-form reviewer reasoning is still
omitted from ReviewResult and feedback. Legacy direct helper calls without a
trusted write scope do not acquire an invented target; old empty-scope records
remain readable. Nonempty scope cannot establish semantic correctness of prose.
Corrected M44 finish admission, M42 truncation recovery, checkpoint lineage,
receipt binding, broker/no-op checks, independent frozen/integration verification
and every configured quota/retry/model/security boundary are preserved.

## Validation and retained artifacts

All commands ran from `D:\003-Work\007-Agentic_Handler` using
`.\.venv\Scripts\python.exe -m pytest -q`, with fresh `--basetemp` and
`--junitxml` paths. Names below have prefix `logs/m11-v45-` and suffix
`-20261102.{log,xml}`; temporary roots use `.test-tmp-m45-` plus the run name.

| Run | Exit | Result | Seconds |
| --- | --- | --- | --- |
| red | 1 | sandbox temporary-directory access errors; not implementation evidence | see retained log |
| red-open / red-final | 1 | test setup errors mixed with expected failures; retained | 0.54 / 0.47 |
| red-confirm | 1 | 8 regressions failed, 4 passed, unchanged production | 0.45 |
| red-conductor | 1 | synthetic fixture HEAD setup mismatch; retained | 2.04 |
| red-conductor2 | 1 | missing structured target reproduced end to end | 7.18 |
| green1 | 0 | 15 passed | 7.35 |
| focused | 0 | requested suites plus new regressions: 81 passed | 55.98 |
| final-new | 0 | 16 passed, including added compatibility/finish assertions | 7.27 |
| final-prompt | 0 | 18 passed after restoring explicit shell prohibition/full reads | 7.60 |
| full | -1 | stopped after final prompt wording changed; partial log retained | interrupted |
| full-final | 0 | 1,236 passed / one known Windows symlink-privilege skip | 542.74 |

The focused command was:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/m5/test_reviewer_planner.py tests/m11/test_repair_diagnosis.py tests/m11/test_repaired_review_pass.py tests/m11/test_repair_context.py tests/m11/test_repair_source_context.py tests/m11/test_worker_tool_guide.py tests/m11/test_noop_patch.py tests/m11/test_finish_admission.py tests/m11/test_finish_profile_checks.py tests/m11/test_truncated_response_recovery.py tests/m11/test_retry_exhaustion.py tests/m11/test_actionable_repair.py --basetemp=.test-tmp-m45-focused --junitxml=logs/m11-v45-focused-20261102.xml
```

Existing assertions were not weakened. The final full command is:

```powershell
.\.venv\Scripts\python.exe -m pytest -q --basetemp=.test-tmp-m45-full-final --junitxml=logs/m11-v45-full-final-20261102.xml
```

## Handoff

Full regression passed. The final test process (exec session49334) exited0 and
is closed; no test process remains pending from this task. Source identity is
`5fc7d43d5fede29bcbc73cf603d6adb22a21fc136f1ef60d90dad54bc29e2a11`. Evidence/file hashes and exact run metadata are recorded in
`logs/m11-v45-validation-20261102.json`. This is deterministic validation, not
package/native/operational qualification. Documentation changes are this file,
`implementation.md` and `progress.md`.

No inference, benchmark, VM installation, cloud call,
promotion or comparison was launched. No architecture deviation was needed.
After deterministic validation, stop. Before any separately authorized fresh
trial, the new source needs its own snapshot, wheel inspection, native execution
and operational qualification. Old M44 seals qualify only old source; do not
edit the old controller's source hash or reuse/reset its failed trial root.
