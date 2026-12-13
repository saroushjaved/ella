# Implementation prompt: repair guidance after the corrected M44 run

You are working in `D:\003-Work\007-Agentic_Handler`. Implement the bounded LocalForge repair-guidance fix below. This prompt was prepared from a read-only investigation of the latest run; the fix has NOT been implemented or tested. Treat the proposed intervention as a hypothesis about improving model behavior, with specific framework defects that can be tested deterministically.

## Scope and working rules

- Read `implementation.md`, the current entries in `progress.md`, and the M11 section of `docs/localforge-approved-plan.md`. Preserve the approved architecture and Linux execution amendment.
- The repository implementation is largely untracked. Inspect `git status` first and preserve existing work. Do not reset, clean, overwrite historical artifacts, or use an old snapshot as the current implementation.
- Implement general orchestration/prompt/feedback improvements. Do not manually repair generated benchmark applications, supply benchmark implementations to the worker, modify protected validation tests, or broaden task write scopes.
- Preserve the corrected M44 completion guard, M42 output-limit recovery, source/check receipt binding, checkpoint lineage, broker validation, and independent frozen/integration checks.
- Keep existing models, context/output limits, 32-turn limit, three-attempt policy, repeated-tool-error limit, call quotas, prompt-byte limit, permissions, and cloud boundary unchanged.
- This task authorizes implementation and deterministic local tests. Do not launch inference, a benchmark, VM installation, promotion, comparisons, or cloud calls. Prepare the changes for later qualification and stop after testing and the handoff.

## Verified current outcome

Use these files instead of stale statements in the handoff:

- `logs/m11-v44-corrected-pipeline-status.json`
- `logs/m11-v44-corrected-local_trials.log`
- `build/m44corrected1/summary.json`
- `build/m44corrected1/expense_cli/w1-s1-r1-a0/r001/record.json`
- `build/m44corrected1/url_shortener/w1-s1-r1-a0/r001/record.json`
- `logs/m11-v44-corrected-full-20261101.log`

The corrected source was qualified and the controller reached `trials_finished`:

- Source identity: `7628232ba0cda0c6a49c133d6e81500c4645b1fefa00b31afaed977e38367b29`.
- Current `.py`/`.json` source files matched `build/m44-corrected-source/localforge` byte-for-byte during the investigation.
- Full regression: 1,220 passed, one known Windows symlink-privilege skip.
- `expense_cli`: acceptance passed, 5/5 tasks, eight attempts, 122 local calls, approximately 2,383.53 seconds.
- `url_shortener`: acceptance failed, 6/10 tasks, ten attempts across the project, 125 local calls, approximately 2,791.14 seconds. Fifteen verification failures, zero integration failures, zero malformed/truncated output rate, no supervisor calls.
- The blocked task is `Store`/`task.repository`. Three dependent tasks remained pending. The project eventually emitted `project_blocked` with `no_safe_ready_task`.
- One successful trial is not reproducibility or release completion. The release gate remains false.

Do not claim a new post-trial live cleanup audit was established by this investigation: the controller's `corrected-audit.log` precedes the trials.

## Exact failure evidence

Define these paths for reading, not mutation:

```text
STATE = build/m44corrected1/url_shortener/w1-s1-r1-a0/r001/state
PROJECT = STATE/projects/a24a8080c80c450d897a3b6992623bc7
DB = STATE/localforge.sqlite3
Task ID = 0084bd24-085c-4e59-b6cf-6876a1366131
```

Read SQLite with `sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)` and select only relevant rows. The retained model-audit files contain a bounded tail of exchanges; `omitted_exchanges` is nonzero, so they are not complete action histories. Earlier actions/results are also visible in request message histories and verification events/artifacts. An audit `outcome: accepted` means the action was admitted; inspect `tool_result.ok` to determine whether the operation succeeded.

Task write scope was only `src/shortener/repository.py` and `tests/test_repository.py`. The already integrated dependency `src/shortener/codes.py` defines `encode`, not `decode`.

Attempts:

1. `aa7c4925-b5e4-4ac5-b803-c28f8dad03ab`: generated source had a Python syntax error around SQL; event 791 contains the failed check. After a source change the worker repeatedly submitted unchanged replacements and hit the repeated-failed-tool limit.
2. `7fb81774-7227-4718-b1a6-22a74979a5a7`: made real progress, but checks failed successively on SQLite `%s` placeholders (events 1018 and 1084), `int(code, 62)` (1130), and importing nonexistent `decode` (1191). It then repeated unchanged replacements and exhausted the same limit.
3. `ab7a69ea-2123-4532-a38d-139548551b1d`: the local reviewer diagnosed the nonexistent dependency symbol and recommended adding it to the dependency. Its structured `recommended_repair_scope` was empty. The worker repeatedly explained that it needed to modify the out-of-scope dependency while actually resubmitting identical `repository.py` content. All three patches were rejected as unchanged. No source repair or new check occurred in this attempt.

Read these files, using UUIDs without hyphens in filenames:

- `PROJECT/model-audits/reviewer-ab7a69ea21234532a38d139548551b1d.json`
- `PROJECT/model-audits/worker-ab7a69ea21234532a38d139548551b1d.json`
- `PROJECT/model-audits/worker-7fb8177472274718b1a622a74979a5a7.json`
- `PROJECT/model-audits/worker-aa7c4925b5e44ac5b803c28f8dad03ab.json`
- `PROJECT/repair-feedback/{attempt-id-without-hyphens}.json`

The broker already supplied clear feedback: the patch leaves contents unchanged, and changing hashes or reasoning does not change file contents. M43 already added a general caller-repair sentence and improved this feedback. Merely repeating that work is insufficient.

The final generated source also closes a cursor before callers fetch from it. That is a visible latent source defect, not a later observed check result. Do not claim that fixing the import alone establishes project acceptance, and do not inject a complete `Store` implementation into production guidance.

## Framework defects and proposed fix

The application errors originated in generated code. The actionable framework gaps are that repair guidance can contain no writable repair target, and the conductor transfers only a short finding description while dropping structured repair scope. These gaps can reinforce the worker's incorrect dependency-repair plan. Fix those gaps without weakening isolation or expanding retries. Improved live success remains unproven until a separately authorized fresh run.

### 1. Require a usable repair target in diagnostic repair reviews

Primary file: `src/localforge/agents/reviewer.py`, `Reviewer.review()`.

Current behavior:

- `repair_review = bool(self.context.previous_attempt_items)` identifies the diagnostic review phase.
- The schema forces `repair`, requires findings and reasoning, and binds `recommended_repair_scope` items to `tool_session.write_scope`.
- However, the scope list may be omitted or empty. The parser's `any(...)` scope check accepts an empty list.

Change only the diagnostic repair phase:

- Require `recommended_repair_scope` explicitly and set `minItems: 1` in its generation schema.
- Independently reject a missing/empty repair scope after parsing. Keep path validation authoritative if a provider ignores the schema.
- Require at least one actionable finding to identify a path within the recommended repair scope, using the existing path-policy helper for file and directory scopes. Select the first such finding for feedback rather than assuming finding zero is actionable.
- Keep dependency paths legal as diagnostic evidence in `affected_paths`. A finding may mention a read-only dependency and a writable caller; do not conflate observed paths with edit permissions.
- Preserve normal post-verification `pass` reviews with empty findings/scope. Do not globally add a minimum to historical `ReviewResult`/`ReviewAction` records or change legacy serialization unnecessarily.
- Preserve the existing behavior when a provider violates a review contract. Do not add hidden reviewer retries or turn a rejected review into a successful review.

This validation cannot determine the semantic correctness of arbitrary prose. Do not claim a nonempty scope alone guarantees a correct repair.

### 2. Make repair guidance explicitly describe a correction inside scope

Primary file: `src/localforge/agents/prompts.py`.

Strengthen the reviewer policy to require the corrective action first in the actionable finding, with the writable target named before background diagnosis. The diagnosis should distinguish the failing caller from the dependency supplying the available API.

Use general instructions along these lines, adapted to the existing style and size budget:

```text
Give a concrete correction in recommended_repair_scope, not only the symptom.
Treat dependencies outside write_scope as read-only contracts. If a caller uses
an unavailable dependency symbol, repair the caller using available APIs or a
helper inside its writable module. Do not assume the dependency must be extended.
Put the writable target and corrective action first in the finding description.
```

Clarify the worker's existing missing-module instruction: that creation rule concerns genuinely missing in-scope modules, not missing symbols in existing read-only dependencies. A replacement must implement the correction, not repeat the same contents with a different explanation.

Do not insert benchmark names, `decode`, base62 solutions, SQL recipes, `Store` implementations, or task-specific answers into production prompts. Compact existing wording as needed: the worker system prompt plus tool guide is currently about 2,987 bytes and must remain strictly below the existing 3,000-byte test limit. Increment only the prompt versions whose text changes. Preserve the tool guide and trust-boundary instructions.

### 3. Preserve actionable scope in the bounded reviewer-to-worker handoff

Primary file: `src/localforge/conductor/feedback.py`; narrowly update the call in `src/localforge/conductor/service.py` if trusted scope is needed.

`with_reviewer_feedback()` currently emits only the first finding's description, clipped to 120 UTF-8 bytes, plus a review hash and omission flag. `compact_repair_items()` subsequently clips that text to 80/40/16 bytes. It drops `recommended_repair_scope` and the finding's paths. Corrective instructions placed after a symptom can disappear.

Implement a bounded representation that:

- Selects the first finding connected to a validated writable repair target.
- Carries a bounded exact target from the validated recommended scope as structured metadata alongside the corrective excerpt. Do not byte-truncate a path into a different path.
- Preserves the selected target through all three existing compaction levels; keep long descriptions clipped at the current limits.
- Uses accurate omission markers when additional findings or targets are omitted. Do not dump all paths/findings into an 8K context or increase budgets to accommodate them.
- Retains the source/attempt binding, evidence hashes, historical-check distinctions, UTF-8 safety, and `UNTRUSTED` labeling. The tool session remains the sole source of authority; a review target never grants write access.
- Continues to read legacy feedback and handle existing direct helper tests without inventing targets. Enforce the new strict requirement when admitting a newly generated diagnostic review, not by invalidating old records.

Prefer using `ReviewResult`'s existing structured fields. Its omission of free-form reasoning is intentional and covered by tests. Keep corrective guidance in findings; do not promote reasoning text into commands or change the persisted domain model just to forward it.

### 4. Keep failure accounting accurate, without broadening this patch

All three failed attempts record only `WorkerLimitError`, producing the same fingerprint. `ConductorService` currently stores `type(exc).__name__`, discarding the specific bounded-stop reason. Record this limitation in the diagnostic/handoff. Do not use it to claim the source errors were identical, increase quotas, reset attempt counters, or classify these failures as truncation/protocol errors.

A typed termination-reason improvement can be a separate follow-up. Do not blindly persist arbitrary exception strings or expand this repair into a telemetry refactor.

## Required deterministic tests

Use scripted providers and synthetic modules such as `src/caller.py` and `src/library.py`; do not embed benchmark solutions. Add focused tests before the implementation and show that the new regressions fail on the unchanged implementation.

1. Diagnostic repair with `recommended_repair_scope=[]` or an omitted field is rejected independently of grammar; generated schema requires a nonempty scope.
2. Out-of-scope scope values remain rejected. A finding mentioning both a read-only dependency and an authorized caller is accepted when its repair target is the caller. An unrelated target with no actionable finding is rejected.
3. Ordinary post-verification `pass` with empty scope remains accepted. Existing non-diagnostic review behavior and historical records remain compatible.
4. A review with a descriptive first finding and a later actionable finding hands off the actionable one. The authorized target survives 120-byte display and 80/40/16-byte compaction, including multibyte descriptions. Omission flags and hashes remain correct.
5. Source mismatch, checksum tampering, cross-task feedback, historical-only diagnostics, and stale completion fences still fail closed where appropriate.
6. A conductor-level scripted repair demonstrates the whole sequence: an in-scope caller has an unavailable dependency import; the diagnostic review recommends a caller correction; the worker receives the exact authorized target and bounded correction, changes only that caller, requests checks, and completes through the existing finish and verification path. This proves plumbing, not model capability.
7. Existing no-op rejection and repeated-failure limits remain enforced. Reasoning alone cannot count as source progress. Existing M44 finish-admission and M42 truncated-response tests continue to pass.
8. Worker tool-guide/prompt tests retain the unchanged 3,000-byte constraint.

Start with these existing suites, plus the new focused tests:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/m5/test_reviewer_planner.py tests/m11/test_repair_diagnosis.py tests/m11/test_repaired_review_pass.py tests/m11/test_repair_context.py tests/m11/test_repair_source_context.py tests/m11/test_worker_tool_guide.py tests/m11/test_noop_patch.py tests/m11/test_finish_admission.py tests/m11/test_finish_profile_checks.py tests/m11/test_truncated_response_recovery.py tests/m11/test_retry_exhaustion.py
```

Then run the full existing regression suite once the focused tests pass, using fresh log/XML names and a fresh pytest temporary directory consistent with this repository. Preserve failures and report exit codes and counts. Do not weaken old assertions to obtain a pass. If a setup limitation occurs, distinguish it from an implementation failure.

## Completion and handoff

- Keep the production change small: normally reviewer admission, prompt text, feedback rendering/compaction, and at most the narrow feedback call site.
- Update the active handoff to reflect the actual M44 results and the new implementation/test status. Do not mark M11 complete.
- List changed files, the demonstrated regressions, validation results, and any unresolved design issue.
- State explicitly that the repair is deterministically tested but live model success is unverified. Do not present an empty-scope rejection or a scripted pass as proof the 9B model now solves the task.
- New source will need its own snapshot, wheel inspection, native execution and operational qualification before any later authorized benchmark. The old M44 seals qualify only the old source. Do not edit the old controller's hardcoded source hash or reuse/reset the failed trial root.
- Stop after the implementation, tests, and handoff. Do not start expensive qualification or model runs as part of this prompt.
