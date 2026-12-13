# LocalForge implementation handoff

This document is the execution companion to [`docs/localforge-approved-plan.md`](docs/localforge-approved-plan.md). That approved plan remains the architectural source of truth. `progress.md` is the resumable execution log.

## Operating rules

Implement exactly one approved milestone at a time. Before each milestone, reread its objective, files, dependencies, validation commands, acceptance criteria, risks, and explicit exclusions in the approved plan. Inspect the current repository before editing. Do not begin the next milestone until the current milestone's acceptance criteria pass.

Use deterministic code for scheduling, state transitions, verification, Git, path policy, budgets, and recovery. Keep model providers behind interfaces. Mock Astra for ordinary tests; real Astra is reserved for explicitly authorized exceptional escalation and never for routine test execution.

If implementation exposes a concrete contradiction, impossible assumption, security flaw, or blocker, write this exact record before changing architecture:

```text
ARCHITECTURE DEVIATION PROPOSED

- Existing decision:
- Problem discovered:
- Evidence:
- Proposed change:
- Files/components affected:
- Migration/rework cost:
- Can implementation continue without this change?
```

Ordinary reversible choices do not require a deviation record. Choose the smallest implementation consistent with the approved interfaces and record the choice in `progress.md`.

## Milestone protocol

For every milestone, update `progress.md` in this order:

1. Set the current milestone and status to `in_progress`.
2. Record the inspected files and relevant repository state.
3. Record the exact files to be created or modified.
4. Implement only that milestone.
5. Run every validation command, capturing command, working directory, exit code, duration, stdout/stderr log path, and any pending process.
6. Fix local implementation failures and rerun the affected validation.
7. Record acceptance results, known issues, deviations, and artifact hashes.
8. Set status to `complete` only when the milestone definition of done passes.
9. Set the exact next approved milestone and first action, but do not start it in the same milestone turn.

## Approved order

```text
M0 prerequisite doctor/toolchain
M1 configuration/domain schemas
M2 SQLite/events/owner lock
M3 Git worktrees/exchange/integration CAS
M4 context engine/typed tools
M5 local inference/worker/reviewer protocol
M6 Windows Sandbox/verification
M7 conductor/scheduler/fake vertical slice
M8 llama.cpp/Qwen hardware qualification
M9 Astra supervisor/budget/escalation
M10 CLI/recovery/operations
M11 MCP/benchmarks/V0.1 release gate
```

## Current M46 handoff (2026-11-15 Asia/Karachi)

The bounded worker failure-accounting fix is implemented offline. WorkerLimitError
accepts only the optional reasons repeated_failed_tool and repeated_observation;
the existing guards attach those reasons without changing predicates or counters.
The conductor sends one class-plus-reason detail to existing settlement and
feedback. Untagged limits, including WorkerOutputLimitError, retain class-name
fallback. No migration, message persistence, prompt, policy or resource change.

New source identity: `4af7a64f84acb6de42a911c660bddfc675983a745915419945cab08c594fd81c`.
The retained qualified source remains
`fc1e3d62c727e2d375abacdbc9ed530db7be8aad3d3cc192660ddab349cda851`.
A read-only comparison against its sealed wheel confirms exactly three changed
production modules: errors.py, agents/worker.py and conductor/service.py.
Historical qualification (1,249 passed/one known skip), Expense acceptance (5/5)
and URL failed acceptance (6/10) belong to their original identities.

The retained red regression reproduced the collision through ProjectRuntime
prepare/run_one. The new suite passes 10 cases; the assigned focused suites pass
148. Full suite: **1,259 passed, one known Windows symlink-privilege skip**, exit 0,
526.344 seconds wall time (522.36 seconds reported by pytest).
[Full run metadata](logs/m46-accounting-full-20261115T135207505756Z.run.json). Exact commands, cwd, duration, exits, stdout/stderr and XML are
in fresh `logs/m46-accounting-*.run.json` records. Permission-denied setup evidence
and the intermediate test-setup failures are retained, alongside the corrected
runs. Existing tests/fixtures were not weakened.

The [preregistered evaluation specification](docs/m11-v46-caller-repair-evaluation-20261115.md)
defines four independent caller tasks, protected checks, scoring, limits, trace
capture and qualification checklist. It is a specification only. The measured
model inability to produce a working caller-local repair remains unresolved.
Reason codes distinguish stop branches, not underlying semantic defects.

The baseline verifier and post-change audit rechecked 340 latest and 336 distinct
prior bound artifact references, historical seals and immutable SQLite integrity.
No historical checkpoint was replaced. The [post-change audit](logs/m46-accounting-post-audit-20261115T135400Z.json)
records the source identity, historical pins and exact production diff.
The latest URL outcome remains SHA-256
`1caf5305e0df3bb488f8727ce4cd32e444297a5f96c5a3a8b6612430e0870294`;
its backup remains
`1cc36b8823693a687d5fb18a1f2020743b54d9283c0e919222f5794c2b305987`.

Next step after this offline handoff: a separately assigned fresh source snapshot,
wheel inspection, native and operational qualification, then idle readiness audit
for this changed implementation. Only subsequent explicit inference authorization
may launch the specified synthetic evaluation. Do not rerun historical fixed-path
controllers. No inference, cloud calls, VM changes, benchmark reruns or promotion
occurred here. M11 remains `in_progress`, release acceptance false, profile
promotion and an eligible nine-trial cohort unverified.

## Earlier M46 qualification and trial history (2026-11-04 through 2026-11-06)

The user authorized fresh source/package/native/operational qualification followed
by live testing. Source remains fc1e3d62c727e2d375abacdbc9ed530db7be8aad3d3cc192660ddab349cda851.
The completed controller was scripts/qualify_m46.py; its stage and exact
commands are recorded in logs/m11-v46-fresh-20261104-approved-status.json.
Do not rerun it: the duplicate-run exception handler overwrites that sealed
status file. The audited next assignment uses a new runner and short root;
see [progress audit](docs/m11-v46-progress-audit-20261104.md) and
[next URL trial prompt](docs/m11-v46-next-url-trial-prompt.md).
Qualification roots retain the 20261104-approved suffix. Historical M44 roots, seals and
controllers remain untouched. Tests and offline package inspection precede guest
installation, native probes, seal, operational qualification and pre-trial audit.
The existing local-only nine-trial runner stops on the first failed acceptance;
512 calls per project, 7,200-second trial deadlines, one worker and reviewer,
zero supervisor calls. Post-trial audit runs even if the runner fails.
No model promotion or release-comparison launch is part of this controller.
All application gates passed: full1,249pass/one known skip (556.55s), inspected
111-module wheel, live native probes/seal, three fixed prerequisites and94
operational tests (109.31s), empty-container pre-trial audit. Immutable evidence:
logs/m11-v46-qualification-20261104.json; prior checkpoint retained separately.
The first local cohort stopped at URL startup; exec session93281 is closed. Expense CLI passed
5/5 acceptance in7attempts,119local calls,2,153.61s. Immutable evidence:
logs/m11-v46-live-results-20261104.json. Its post-audit passed; all owned runs
stopped, no containers/model processes remained. URL startup blocked at0calls:
the long cohort root put its worktree .git beyond Git's Windows path boundary.
Matching-length model-free replay failed; two-character-shorter replay passed.
The blocked root is retained. The new URL-only diagnostic under build/m46url1
was interrupted after4/10 tasks integrated and45worker call reservations
(44returned usage events, no reviewer call). Its process/session
disappeared, and the next observation found no model/Python process and the VM
off. A later read-only Windows log audit corroborates an unexpected host shutdown
around02:26 and restart around10:53 Asia/Karachi; the precise shutdown cause is
unknown. Evidence:logs/m11-v46-host-interruption-audit-20261104.json.
The original7,200-second deadline had elapsed.
No inference was restarted. Existing recovery marked its repository attempt
INTERRUPTED; the project is durably PAUSED and journal blocked/execution_interrupted.
All31owned sandbox runs were stopped. After the user restarted the pinned VM,
the live audit passed with no containers and no model processes. Evidence:
logs/m11-v46-url-results-20261104.json; source/package/first Expense evidence
is bound transitively. No pending owned process or exec session remained at close.
Source, model/settings/security pins and all per-project limits are unchanged.
scripts/inspect_m46_progress.py reads the journal/SQLite state without mutation.
Inspect actual acceptance and post-trial cleanup before any success claim.
One Expense acceptance is now verified. Representative reproducibility, nine-trial
profile qualification and release comparisons remain open. M11 is in_progress;
release gate false. URL acceptance is unverified, not a measured model failure.
A future URL diagnostic needs a fresh short root and the original limits; retain
the interrupted root and its elapsed deadline. The2026-11-04 progress audit
verified336bound artifacts and preserved all three seals; it performed no new
inference or live-health probe. Follow the linked next URL trial prompt for one
new bounded diagnostic, then stop and report. See progress.md for exact commands,
roots, logs and hashes.

### Fresh URL diagnostic blocked at executor readiness (2026-11-06 Asia/Karachi)

The prerequisite audit verified the qualified source, settings, profile,
fixture, wheel, snapshot, native and operational gates, and all 336 artifacts
bound by the three historical seals. The new wrapper passed its no-inference
preflight and rejected a direct launch and existing root or output paths. The
resolved worktree `.git` path under the still-absent `build/m46u2` is 236
characters.

Both live audits failed at pinned SSH management health. Hyper-V denied this
session permission to inspect VM state. An administrator must run
`scripts/resume_linux_vm_m46_url2.ps1` to inspect the pinned VM and start it if
it is off. After the helper reports readiness, rerun the pinned live audit
with fresh stdout, stderr and exit files. A passing audit with an empty
executor is required before launching `scripts/launch_m46_url2.ps1` once.

The blocker record is
[`readiness-blocked.json`](logs/m11-v46-url2-20261105T202601Z/readiness-blocked.json).
There was no trial owner, task attempt, local or cloud call, or SQLite database.
Acceptance remains unmeasured and trial cleanup was inapplicable. M11 remains
`in_progress`, the release gate is false, and profile promotion is unverified.

### Fresh URL diagnostic completed with failed acceptance (2026-11-06 Asia/Karachi)

The administrator started the pinned VM. The first post-boot audit failed at
SSH health. After pinned health responded, a fresh audit verified the installed
identity, current gates, and empty dedicated executor. The launcher then ran
exactly one trial from `build/m46u2` with the qualified identities and the
original 512-call and 7,200-second limits.

The journal reached `complete` with `acceptance_success=false` in 1,763.31
seconds of measured project time. Six of ten tasks integrated locally.
The repository task exhausted its initial, local repair, and reviewer-guided
attempts with implementation failures. The scheduler recorded
`no_safe_ready_task` with three tasks pending and the project durably paused.
Ten attempts ended, with six passed and four failed. All 95 worker and one
reviewer reservations returned usage. Cloud calls and human rescues were zero.

Cleanup passed with all 44 owned sandbox records stopped, no owned Windows
processes, and zero containers in the fresh SSH audit. The immutable
[outcome](logs/m11-v46-url2-20261105T202601Z/outcome.json) binds the journal,
report, [SQLite backup](logs/m11-v46-url2-20261105T202601Z/state.sqlite3), logs,
ownership records, model and repair evidence, and the prior seals. All 340
bound hashes and SQLite integrity were verified.

The authorized diagnostic is closed. URL acceptance remains unmet, M11
remains `in_progress`, the release gate is false, and profile promotion and
the eligible nine-trial cohort remain open.

## Prior M46 handoff (2026-11-02)

M11 remains in_progress; release gate false. The audited reviewer-path defect
is fixed in src/localforge/agents/reviewer.py only. Every recommended path and
every diagnostic finding path is validated before connectivity checks; malformed
model paths become ActionValidationError before the rejected audit is recorded.
The existing conductor failure path settles the attempt, without broader catches.
13 permanent regressions reproduced before repair; focused97 passed; full1249
passed/one known Windows symlink-privilege skip in539.47s,exit0. No pending test
process. Source fc1e3d62c727e2d375abacdbc9ed530db7be8aad3d3cc192660ddab349cda851.
See [M46 evidence and handoff](docs/m11-v46-review-path-contract.md) and
logs/m11-v46-validation-20261102.json for commands, counts and hashes.
Worker-v16/reviewer-v3, 2,995-byte worker prompt, limits and boundaries unchanged.
No architecture deviation. WorkerLimitError-only accounting remains deferred.
Live success is unverified. Stop after this handoff; new source snapshot,
inspected wheel, native execution and operational qualification are required
before separately authorized trials. No inference/VM/qualification/cloud launch.

## Prior M45 repair guidance handoff (2026-11-02)

M11 remains in_progress; release gate false. Corrected M44 source
`7628232ba0cda0c6a49c133d6e81500c4645b1fefa00b31afaed977e38367b29`
was qualified and its controller reached `trials_finished`. Full regression:
1,220 passed / one known Windows symlink-privilege skip (527.50s).
Expense acceptance passed 5/5 in eight attempts, 122 local calls, 2,383.53s.
URL shortener failed acceptance at 6/10 in ten project attempts, 125 local
calls, 2,791.14s; 15 verification failures, zero integration failures,
zero malformed/truncated output rate and zero supervisor calls. Repository
exhausted its three attempts; three dependent tasks stayed pending and the
project emitted `no_safe_ready_task`. One successful trial establishes neither
reproducibility nor release completion. No new post-trial live cleanup audit is
established: the controller's corrected-audit.log precedes these trials.

M45 implements diagnostic review admission with a nonempty writable repair scope
and a finding connected to it; corrective-action-first caller guidance; and
bounded feedback preserving the first connected finding plus one exact validated
target through all compaction levels. Prompt versions worker-v16/reviewer-v3;
worker policy plus unchanged tool guide is 2,995 bytes (<3,000).
Only agents/reviewer.py, agents/prompts.py, conductor/feedback.py and the narrow
service.py feedback call change in production. Legacy records remain readable;
the tool session remains the authority. See tests/m11/test_actionable_repair.py
and [M45 diagnostic](docs/m11-v45-repair-guidance.md).

Deterministic admission/handoff regressions reproduced before implementation;
focused81 passed; final prompt/new tests18 passed; full regression1,236 passed /
one known Windows symlink-privilege skip in542.74s, exit0. Final source
`5fc7d43d5fede29bcbc73cf603d6adb22a21fc136f1ef60d90dad54bc29e2a11`. No model,
benchmark, VM, packaging/native qualification, promotion, comparison or cloud
run is authorized in this repair task. Live model success remains unverified.
New source needs its own snapshot, inspected wheel, native execution and
operational qualification before a separately authorized trial. Old M44 seals
qualify only old source; retain its controller hash and failed root unchanged.

Known limitation: conductor failure feedback stores only `WorkerLimitError`,
so all three fingerprints match despite different source/check failures.
Typed bounded-stop reasons are a separate follow-up. No retry, quota, scope,
model, context/output limit, permission or cloud-boundary changes.

## Prior sealed handoff (2026-10-29, V31 profile finish qualified)

Read the [current checkpoint](logs/m11-checkpoint-2026-10-26.json) and
[V31 diagnostic](docs/m11-v31-linux-diagnostic.md). Required profile syntax/lint
checks now precede validated finish, with normal repair after failure. Full1095/
one known skip, focused32 plus repair33, all108 modules, q31-3 live probes and
m31op1 operational94 passed. Diagnostic integrated summary/export (2/5), 39 local
calls, no cloud. The model exited and final empty-container audit passed.

Next bind generated read_file preimage hashes to the selected verified file;
stale file hashes blocked storage repair. Amount degeneration also remains.
Qualify source changes as fresh cohorts; preserve pins/caps/cloud boundary.
M11 remains in_progress until representative acceptance/comparisons pass.

## Earlier handoff (2026-10-29, V30 decision order and reducer fixed)

M11 remains in_progress. Read the [current checkpoint](logs/m11-checkpoint-2026-10-26.json)
and [V30 diagnostic](docs/m11-v30-linux-diagnostic.md). Six regressions reproduced
the reducer lifetime and HTTP schema-order defects; both are fixed. Full1089pass/
one known skip, focused49, matching108 modules, q30-1 live probes and m30op1
operational94 passed. Diagnostic integrated summary/export (2/5), using26 local
calls and no cloud calls. Generation field order is corrected and the reducer
shutdown warning is absent. Model/container drain and final audit passed.

Next investigate required worker checks versus integration Ruff before finish,
and amount numeric degeneration. Preserve pins and existing limits; qualify
any new source cohort. Representative acceptance/comparison remain open.

## Earlier handoff (2026-10-28, V29 existing-target feedback qualified)

M11 remains in_progress. Read the [current checkpoint](logs/m11-checkpoint-2026-10-26.json)
and [V29 diagnostic](docs/m11-v29-linux-diagnostic.md). V29 passed 1,083 regression
tests/one known skip, 42 focused tests, all 108 packaged module comparisons,
fresh Linux execution q29-1 and operational m29op1 qualification (94 tests).

The dedicated VM had been off; administrator resume restored it without network
changes. One expense diagnostic integrated CSV export only (1/5), with 47 local
calls and no cloud calls. All seven verification runs stopped, the model exited
and final empty-container/health/admission audit passed. VM remains running.

Investigate the pending reducer-task shutdown warning before further diagnostics,
then the repeated failed patches/reads despite explicit feedback. Preserve the
V28 finish step and all model/security pins. Source changes require a fresh
qualified cohort; representative acceptance and the comparison matrix remain open.

## Earlier handoff (2026-10-27, V28 worker finish qualified)

M11 remains in_progress. Read the [current checkpoint](logs/m11-checkpoint-2026-10-26.json)
and [V28 diagnostic](docs/m11-v28-linux-diagnostic.md) before resuming.

- Full regression: 1,078 passed, one known Windows symlink-privilege skip.
- Linux execution build/linux-vm/q28-1 and operations build/m28op1 qualified.
- Diagnostic build/m28diag1: summary and CSV export integrated (2/5 tasks);
  amounts and storage blocked, CLI pending, overall acceptance false.
- All 12 owned verification runs stopped and the model exited at the final audit.
  The dedicated VM intentionally remains running. No cloud calls occurred.
- Exact source, wheel, settings, identity and artifact hashes are in the checkpoint.

The source-bound finish step is qualified. Inspect the retained unchanged-patch
and storage import/policy/read loops next; see [progress.md](progress.md#exact-next-action).
Any source change requires a fresh qualified cohort before another trial.

## Resume procedure

1. Read the approved plan, its [Linux amendment](docs/localforge-linux-execution-amendment.md),
   this handoff, the current checkpoint and the latest progress entry.
2. Check Git status and pending processes. Verify the last completed
   qualification evidence instead of rerunning unrelated work.
3. Perform the exact next action in progress.md, preserving the approved
   interfaces, source/identity bindings, model pins and security limits.
4. Append a dated progress entry when work advances or a blocker changes.
   Preserve historical entries and their raw artifacts.

## Required progress entry fields

Each meaningful entry records timestamp, milestone/status, changed files,
behavior, commands with working directory/exit code/duration, log and artifact
paths/hashes, pending processes, deviations, known issues and exact next action.

## Scope guard

The approved plan is LocalForge. A later request to build a different product is
a scope replacement: identify that product's approved plan and repository before
coding it. The architecture-deviation template applies only to changes within
LocalForge.

## History

Superseded handoffs, the completed M0 contract and plan-recovery narrative are
preserved in the [byte-exact implementation archive](docs/history/implementation-through-v28-20261027.md).
The [history index and hashes](docs/history/README.md) document the cleanup.
The original approved plan remains at its original path with SHA-256
a45e8ffb31131b0f12606a233cecc54937e5c647011c96a0217896defb78e302.

<!-- M46 accounting closeout: full validation and historical seal recheck passed. Evidence: logs/m46-accounting-evidence-20261115T140154124624Z.json -->
