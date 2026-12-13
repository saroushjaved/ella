# M46 progress audit — 2026-11-04

Application qualification and one live Expense CLI acceptance are verified.
URL Shortener acceptance is still unverified: its fresh short-root trial was
interrupted during a host shutdown. M11 remains `in_progress`; model profile
qualification, reproducibility, release comparisons and the release gate remain open.

This audit checked retained evidence and Windows event logs. It launched no
tests, inference, VM, benchmark or cloud call. It did not re-probe current VM
health. The next live run must perform a fresh health/idle audit.

## Verified progress

| Area | Evidence-backed result |
| --- | --- |
| Source and regression | Current Python implementation hash matches the qualified snapshot. Full regression: 1,249 passed, one known Windows symlink-privilege skip; no failures or errors. |
| Package | Wheel, snapshot and current source match for all 111 Python modules and four declared JSON resources. Five generated .NET build JSON files are outside declared Python package data. |
| Native executor | Retained isolation, resource, tamper, cancellation and recovery qualification validates against the pinned installed identity and wheel. |
| Operational gate | Three fixed prerequisite projects and 94 operational tests passed. Independent source/settings/backend gate validation passes. |
| Expense CLI | One accepted live result: 5/5 tasks, seven attempts, 119 returned local completions (118 worker, one reviewer), 2,153.61 seconds. No cloud calls, human rescue, integration failures, malformed/truncated output or unavailable measurements. |
| First URL startup | Blocked before inference: zero calls/attempts, ten pending tasks. A long Windows worktree path prevented Git from reading `.git`. |
| Short-root URL | `build/m46url1`: four integrated tasks, six pending, four passed attempts and one interrupted attempt. There are 45 worker call reservations but only 44 returned `local_model_usage` events; no reviewer call. Journal: `blocked/execution_interrupted`, result null; project durably `PAUSED`, no active attempt. |
| Retained cleanup | All 31 short-root URL native/preflight/verification ownership records are stopped. The final readiness audit found no containers; final model inventory was empty. These are recorded observations, not a new live-health assertion. |

Expense storage needed two failed 32-turn attempts, followed by one successful
reviewer-guided repair. This is valid measured acceptance, but one result does
not establish reliable model performance across projects or repetitions.

## Findings that affect the next step

### 1. Do not rerun the old qualification controller

`scripts/qualify_m46.py:51` refuses an existing status file. However, its outer
exception handler at lines 102–103 calls `status("stopped", ...)`, and `status()`
at line 31 uses `write_text()` on that same existing file. A duplicate launch
therefore overwrites sealed status evidence even while refusing the run.

`logs/m11-v46-live-results-20261104.json` binds the status file's current hash.
The current evidence is intact. This finding is established by static inspection;
the destructive duplicate-launch path was not executed. Preserve this historical
script and use new runner/status/log paths. Any new controller must reject an
existing run before its error handler can write to that run.

Other historical runners, recorders and VM resume scripts also use fixed output
paths. Read them as references; do not rerun them against sealed evidence.
`qualify_m46_url.py` accepts no root argument, and `inspect_m46_progress.py`
allows only the two old roots. Appending `--root build/m46u2` does not make either
one a suitable new-trial tool.

### 2. Windows records corroborate a host interruption

The trial began at 02:14:59 on November 4, Asia/Karachi. Its last application
events were at 02:26:59. Windows EventLog event 6008 reports an unexpected previous
shutdown at 02:26:48; Kernel-General event 12 records startup at 10:53:19, and
Kernel-Power event 41 records a reboot without clean shutdown. This corroborates
a host interruption around 02:26 and subsequent restart around 10:53. The precise
cause of the shutdown remains unknown; these events do not establish a model,
GPU, power-supply or OS defect.

The original 7,200-second deadline had expired before recovery. No inference was
restarted. A detached runner can survive loss of a chat tool session, but cannot
survive a host shutdown. The next trial needs durable process identity, an
absolute UTC deadline, bounded monitoring and preserved interruption evidence.

The last repository check complained about a generated `codes.decode()` caller
against an `encode()`-only dependency. The first repository attempt was still
active, and the reviewer had never run. This is neither exhausted repair nor a
completed failed acceptance result. Do not patch the generated answer, prompts
or repair policy based on this incomplete observation.

### 3. Keep the new trial root short

The retained model-free replay failed with a 256-character worktree path
(`.git`: 261 characters); a two-character-shorter replay passed (`.git`: 259).
Actual short-root URL startup also succeeded. This supports a short-root
workaround; it does not establish that production long-path handling is fixed.

`build/m46u2` was absent at audit time. Substitution into the real worktree layout
gives a 231-character worktree path and a 236-character `.git` path. Recheck
absence and resolved path length before launch. Preserve the old roots in place.

## Evidence and method

The new read-only verifier, `scripts/audit_m46_handoff.py`, validated 336 distinct
hash-bound artifacts across the three sealed records below, current source and
snapshot identity, declared package contents, regression XML, native/operational
validators, fixture identity, trial reports, read-only database snapshots, call
ledgers and stopped ownership. The current checkpoint equals the final URL seal.
It did not rerun the historical controllers or repeat the regression suites.

All paths below are relative to `D:\003-Work\007-Agentic_Handler`.

| Record | SHA-256 |
| --- | --- |
| `logs/m11-v46-qualification-20261104.json` | `3f11198da0ae54ce62ae8fb6994fa12a9d880638425479a459692de0a3b8fc72` |
| `logs/m11-v46-live-results-20261104.json` | `6805359ca664f09047bf86148fbe9dc718766dfeca991dd9c52cb9bb4ec33f32` |
| `logs/m11-v46-url-results-20261104.json` | `f40789d9210983416f257f6c691c090e417e633dd9ea89a16c72cae91ee3d72d` |
| `logs/m11-v46-progress-audit-20261104.json` | `4466ea3adb2dfac078bd63bb510e67b12b16f31bc316bfa29d849608ea4cb543` |
| `logs/m11-v46-host-interruption-audit-20261104.json` | `5d282b468c171adda273db0661d31793f2989407ce034102aec5b888f05954ed` |

The verifier's SHA-256 is
`d86589f116b8aab046cf8aba07331478ebc5c26c8405d6253b53e32d61dd6186`.
Its output is single-use and already exists; preserve both. The Windows event
export is separate new evidence, not retroactively inserted into the old seals.

Qualified identities:

```text
source:   fc1e3d62c727e2d375abacdbc9ed530db7be8aad3d3cc192660ddab349cda851
settings: 4551409b16e6f9afb1e4c7a1128fe0f7b9f10d8fc41f8aab9ab8e4c32c628366
profile:  f8495fd788eb307074fde5e2ecf8042b0da54abee6c75a663f2f9766bbda091e
wheel:    caaec800432a6b7f93258a68a88f50b9c24e7c57ffa50fd92aa2a6bb1745dc5e
```

Qualification roots: `build/m46-source-20261104-approved`,
`build/m11-wheel-m46-20261104-approved`, `build/linux-vm/q46-20261104-approved`,
and `build/m46op-20261104-approved`.

## Recommended next assignment

Run exactly one fresh, short-root URL-only diagnostic with the unchanged
qualified implementation, candidate profile, policy and original limits. Verify
live readiness, supervise the run, preserve its terminal result and cleanup
evidence, then stop. A source change would require new source/package/native/
operational qualification; no production repair is justified by the unfinished
URL attempt alone. One new URL acceptance would still leave the nine-trial
profile qualification and release work open.

The executable handoff is in
[the next URL trial prompt](m11-v46-next-url-trial-prompt.md). Writing this prompt
did not launch that trial.
