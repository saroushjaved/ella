# Continuation prompt: one fresh, bounded M46 URL trial

You are working in `D:\003-Work\007-Agentic_Handler` on Windows/PowerShell.
Continue the already authorized local qualification work. Complete **one fresh
URL Shortener live diagnostic**, preserve its result and cleanup evidence, update
the handoff, and stop. Do not expand this into a production repair, repeated
search for a passing run, nine-trial cohort, model promotion or release comparison.

## 1. Read the current state before taking action

Read these files, in order:

1. `docs/m11-v46-progress-audit-20261104.md` and the active M46 section of
   `implementation.md`.
2. The final M46 entries in `progress.md`,
   `logs/m11-v46-progress-audit-20261104.json`, and the three sealed records named
   in the audit. Treat older dated handoffs as history.
3. `docs/localforge-linux-execution-amendment.md` and the M11 section of
   `docs/localforge-approved-plan.md`.
4. `scripts/qualify_m46_url.py`, the `CompletionBudget` and
   `QualificationFactory` classes in `scripts/qualify_m39_candidate.py`, and
   `scripts/audit_linux_executor.py`. Read their code; do not run historical
   qualification controllers or recorders.

Established facts:

- Source/package/native/operational qualification passed. Full regression was
  1,249 passed plus one known symlink skip; operational regression was 94 passed.
- Expense CLI has one valid accepted 5/5 result: seven attempts, 119 local calls,
  no cloud or human rescue. Do not repeat it in this assignment.
- The first URL launch failed before inference because its worktree path was too
  long. A short-root replay and subsequent URL startup passed.
- `build/m46url1` was interrupted by the host shutdown after four of ten tasks
  integrated. It has 45 worker reservations, 44 returned usage events and zero
  reviewer calls. Recovery left it PAUSED with no active attempt; its journal is
  `blocked/execution_interrupted`, result null. Its original deadline expired.
- Windows logs corroborate an unexpected shutdown around 02:26 and restart
  around 10:53 on November 4, Asia/Karachi. The exact shutdown cause is unknown.
- The last URL task error was inside an unfinished first attempt. Do not treat
  it as exhausted repair failure or manually supply a corrected benchmark answer.
- The retained final cleanup audit passed. Current VM readiness must be checked
  again. M11 remains `in_progress`; release gate and model promotion remain false.

Inspect `git status --short`. Much of the implementation is untracked. Preserve
all existing work. Do not reset, clean, move, delete, or reuse historical roots.

## 2. Keep the qualified identities and policy fixed

```text
source SHA-256:
fc1e3d62c727e2d375abacdbc9ed530db7be8aad3d3cc192660ddab349cda851
settings fingerprint:
4551409b16e6f9afb1e4c7a1128fe0f7b9f10d8fc41f8aab9ab8e4c32c628366
candidate profile fingerprint:
f8495fd788eb307074fde5e2ecf8042b0da54abee6c75a663f2f9766bbda091e
wheel SHA-256:
caaec800432a6b7f93258a68a88f50b9c24e7c57ffa50fd92aa2a6bb1745dc5e
```

Use `.venv\Scripts\python.exe`,
`docs/linux-executor-9b-qualification.toml`, and
`build/m46op-20261104-approved/qualification.json`.
The qualified wheel is
`build/m11-wheel-m46-20261104-approved/localforge-0.1.0.dev0-py3-none-any.whl`.
Native identity and gates are under `build/linux-vm`.

Keep Qwen3.5-9B-Q4_K_M, one worker, one inference slot, one sandbox slot, local
reviewer enabled, supervisor disabled and zero cloud calls. Keep 512 reserved
local calls per project, the 7,200-second trial deadline, 32 turns per worker
attempt and the existing three-attempt policy. Context/input/output/safety limits
remain 8192/5888/2048/256; prompts remain worker-v16/reviewer-v3.

Do not change production source, package data, fixtures, protected checks,
dependency images, prompt/schema text, repair scope, SSH/security policy, model
files or quotas. Generated code and protected checks run only through the
qualified Linux executor. Do not execute generated benchmark code on the host.

## 3. Verify prerequisites without rewriting old evidence

Verify the three seal hashes in the audit and every entry in their
`artifact_sha256` maps. Recheck current source, settings, profile, fixture,
package/snapshot and native/operational identities with the existing validators.
`scripts/audit_m46_handoff.py` shows the read-only checks, but its `main()` writes
a fixed output that already exists. Reuse its checks in a new file/output if
needed; preserve that verifier and its report. Do not compare raw TOML-file SHA
to the settings fingerprint; use `LiveExecutor.settings_sha256`.

If a protected identity or evidence hash differs, stop before inference and
report the exact difference. Do not regenerate a seal to conceal drift. Reuse
the passing suites and package when their bindings are unchanged. A production
change requires fresh regression, package, native and operational qualification
before further live testing; that is outside this bounded assignment.

Choose a new evidence prefix containing the current UTC timestamp. Never
overwrite an existing log, report, status or database snapshot. Historical
scripts are hash-bound evidence too. In particular:

- **Do not run `scripts/qualify_m46.py`.** Its duplicate-run exception handler
  overwrites the existing sealed status file.
- **Do not run `scripts/qualify_m46_url.py` against the old root.** It hardcodes
  `build/m46url1` and has no `--root` option.
- Do not rerun old `record_m46_*`, worktree replay, VM resume or interruption
  recovery scripts. Read them as implementation references only.
- Do not resume/reset `build/m46url1`, extend its deadline, or copy its generated
  code into a new run. Do not combine results across roots for qualification.

Run a fresh read-only live audit, capturing stdout, stderr and exit code under
your new evidence prefix:

```powershell
.\.venv\Scripts\python.exe scripts/audit_linux_executor.py --config docs/linux-executor-9b-qualification.toml
```

Require matching installed identity, valid current gates and an empty dedicated
executor. If SSH is unavailable, inspect readiness before inferring failure.
If the VM is off, start only the existing `LocalForge-Ubuntu-Executor`, GUID
`55bb758d-380f-416a-9245-8494931a4495`, with unchanged network settings. Adapt the
identity-bound resume helper into a **new** script with a new exclusive report.
Windows administrator access may require the user to run that concrete script;
the prior automatic UAC attempt showed no visible prompt. Do not repeatedly
request a nonexistent prompt or relax permissions/SSH pins. After readiness,
retain a new passing audit; preserve failed boot-time observations as well.

## 4. Prepare one new short-root runner

Use `build/m46u2` if it is still absent. It was absent during the audit; its
projected worktree `.git` path was 236 characters. Recheck the fully resolved
layout, including all UUID components, and keep that path below 250 characters.
If the root exists, inspect its owner/state; choose another absent, equally short
root without modifying it. Do not add a long timestamp to the trial root; put
timestamps in external log names.

Create `scripts/qualify_m46_url2.py` (or another absent filename) from the small
URL-only runner. Change the root/evidence identity, add the prerequisite and
durable-lifecycle checks, and preserve the execution logic:

```text
LiveExecutor(..., settings=qualified_settings,
             allow_supervisor=False, timeout_seconds=7200)
QualificationFactory(..., execution_backend='linux_docker', budget=budget)
CompletionBudget(new_root / 'qualification-budgets', identity)
Configuration(workers=1, reviewer=True, supervisor=False)
trial = ('url_shortener', configuration, 1)
budget.activate('url_shortener/w1-s1-r1-a0/r001')
await harness.run([trial], max_trials=1)
finally: await executor.close()
```

Record `diagnostic_only=true`, `qualification_only=true`, cloud authorization
false, source/settings/profile fingerprints, runner hash, operational evidence
path/hash and original limits in the new identity. Retain the existing narrowly
scoped candidate-profile allowance in `QualificationFactory`; do not remove the
ordinary model qualification gate from production.

Reject existing output paths before writes; exception logging must never touch a
prior run. Verify the new wrapper's no-inference preflight and guard paths before
launch. If an additional Git startup smoke is needed, use a separate fresh,
model-free repository at the proposed path length; preserve its result. Do not
reuse the fixed old replay roots or run benchmark-generated code on Windows.

## 5. Launch once and monitor to a bounded outcome

Launch the new runner using a new hidden PowerShell `Start-Process` wrapper with
unique stdout/stderr files, the workspace as working directory, and exactly one
owner. Record the PID, actual process creation time, executable/full command,
root, runner/source/settings hashes, start time and **absolute UTC deadline**.
Write the deadline before inference; retain `LiveExecutor`'s 7,200-second limit.
Supervision must not allow inference beyond the earlier absolute deadline.

Monitor roughly once per minute using the journal, read-only SQLite connection,
call ledger, logs and actual process identity. A chat tool session ID is not
proof that the process is alive or dead. Do not launch a second owner after a
tool timeout. `inspect_m46_progress.py` only accepts old roots; use a new copy
with the new root allowed or equivalent read-only queries, preserving the old
file. Distinguish reservations from returned completions in updates.

Let the worker and reviewer perform the ordinary attempts without your supplying
answers or editing their worktrees. Stop on the terminal result, call cap,
deadline, identity drift or an explicit user stop. No automatic second trial,
extra attempts, refreshed budget or deadline extension. Detached execution does
not protect against an OS shutdown; do not change power/security settings or
restart the PC to improve this run.

If the owner disappears, first verify PID/creation time/command and whether a
matching process still exists. If it truly died, preserve journal, database and
logs before narrowly scoped existing recovery. Mark abandoned work interrupted
and pause durably where needed, without inference. Do not restart this trial
even if some original budget remains; report the interruption and stop.

## 6. Close, verify, record and report

Always close the owned executor and audit cleanup, including on exceptions or
deadline expiry. Use existing ownership-aware cancellation/recovery. Verify
stopped ownership records, no owned model process and a fresh passing
`audit_linux_executor.py` result with no containers. Preserve failed audits and
cleanup errors. Do not kill all Python/model processes, delete arbitrary
containers, or stop the VM as blanket cleanup.

Classify the result from `TrialRecord` and its hash-bound `ProjectReport`:

- **Accepted:** terminal `complete`, non-null result,
  `acceptance_success=true`, all ten canonical tasks integrated locally, matching
  fixture/source/settings/report hashes, zero cloud/human rescue and no missing
  required measurements. Runner exit zero alone is insufficient.
- **Measured failed acceptance:** a complete measured result explicitly reports
  failure. Retain its attempts, failures, reviewer evidence and counters.
- **Blocked/interrupted:** preserve its actual reason and available counters;
  if result is null, state that acceptance was not measured. Never invent totals
  or convert partial task progress into acceptance.

Write a new immutable outcome record and fresh SQLite backup. Bind the prior
seal, new identity/runner/launcher, journal, summary, report if any, call ledgers,
model/repair audits, ownership, process/deadline record, stdout/stderr, exit
status and cleanup evidence with hashes. Record UTC start/end times and both
reserved-call and returned-usage counts, split by worker/reviewer. Preserve
failure evidence even when the acceptance or cleanup gate does not pass; do not
make evidence recording depend on success.

Update the active handoff and append to `progress.md`. If updating the current
checkpoint, retain its prior bytes under a fresh name first; never edit the
three immutable M46 seals. Recheck source and prior seal hashes after the run.

In your final response, give the outcome, task/attempt/call counts, duration or
interruption limits, cleanup status, exact evidence paths and remaining blocker.
Keep M11 `in_progress`, release gate false and profile promotion unverified.
Even a passing URL diagnostic does not satisfy the nine clean trials in one
eligible cohort. Stop here; do not invoke a finalizer, start Expense/Job Service,
broaden into a production fix or claim release readiness.
