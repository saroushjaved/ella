# LocalForge resumable progress

Last updated: 2026-10-26

## Current milestone

M11 — MCP, benchmarks and V0.1 release gate

Status: `in_progress` (M0–M10 complete; Linux benchmark adapters qualified; representative acceptance and release gates pending)

## Repository state

- Workspace: `D:\003-Work\007-Agentic_Handler`
- Git initialized on 2026-09-15. M0–M5 source and tests exist but remain
  untracked; no implementation commit or persistent additional worktree exists.
- Approved architecture: [`docs/localforge-approved-plan.md`](docs/localforge-approved-plan.md)
- Execution handoff: [`implementation.md`](implementation.md)
- This is the single progress record: Windows resolves `progress.md` and `PROGRESS.md` to the same file.

## Planning checkpoint (2026-09-14; historical)

- Audited the workspace and applicable instruction files.
- Confirmed no workspace `AGENTS.md`; `C:\Users\PC\.codex\AGENTS.md` is empty.
- Saved the approved architecture in `docs/localforge-approved-plan.md`.
- Saved the first implementation handoff in `implementation.md`.
- Created this lowercase resumable progress file for future milestone updates.
- No implementation code has been added.

## Planning environment snapshot (historical; latest validation below supersedes it)

- Windows 11 Pro build `10.0.26200`.
- AMD Ryzen 9 7900X, 12 cores.
- Approximately 63 GiB system RAM.
- NVIDIA GeForce RTX 5060, 8151 MiB VRAM.
- `nvidia-smi` observed approximately 1445 MiB VRAM in use at audit time; this is not a fixed reservation.
- Available commands: Git 2.55, `rg`, `dotnet`, `nvidia-smi`.
- Missing or unresolved: real Python installation, `uv`, WSL, Docker/Podman, llama.cpp/llama-server, Ollama, Windows Sandbox feature/CLI.

## Planning commands (historical)

| Command | Result |
|---|---|
| `Get-ChildItem -Force -Recurse` | Workspace was empty before plan/progress artifacts were created |
| `rg --files --hidden --no-ignore -g AGENTS.md` | No workspace instruction files |
| `git --version` | `git version 2.55.0.windows.5` |
| `nvidia-smi --query-gpu=name,memory.total,memory.used,driver_version --format=csv,noheader` | `NVIDIA GeForce RTX 5060, 8151 MiB, 1445 MiB, 581.42` |
| `python --version` | Microsoft Store execution alias; real Python is not installed |
| `wsl --list --verbose` | WSL is not installed |
| `dotnet --info` | Not yet run for this implementation request |
| `python -m localforge doctor` | Not run; implementation has not started |

## Files created in planning

- `implementation.md` — milestone execution protocol and M0 contract.
- `progress.md` — canonical lowercase resumable progress record.

## Planning deviations

None. This turn is documentation-only and does not change the approved architecture.

## Pending processes

None at the latest M6 audit. `wsb list --raw` returned an empty inventory;
the process audit found no live Python, .NET, `wsb`, Windows Sandbox, or guest
runner process. The earlier Roslyn compiler server (PID 39596) was stopped.

## Current known issues

- The `py` launcher is absent, but the pinned workspace Python 3.12.12 and project `.venv` pass M0.
- Workspace-local .NET SDK 8.0.425 now builds M6. The conservative M0 `doctor`
  still reports the system-installed .NET runtime as lacking an SDK because it
  deliberately excludes executable lookup inside the project tree; use the
  explicit `scripts/build_guest_runner.ps1` build result for M6 evidence.
  Windows Sandbox feature was enabled on 2026-09-23 through UAC and the system
  restarted. The Store Sandbox 0.8.107.0 and `wsb.exe` app alias are installed;
  live M6 qualification passed. Workspace-local CUDA 12.8.93, CMake/Ninja,
  MSVC 19.29, pinned llama.cpp and pinned Qwen are qualified by M8.
- The host test token cannot create a filesystem symlink (`WinError 1314`), so
  that one physical-symlink fixture skips. Link rejection remains covered by an
  actual Windows junction, actual hardlink and ADS tests, and a Git `120000`
  symlink-tree rejection test.
- The Python AST context index intentionally does not resolve dynamic imports;
  this is the M4 plan's recorded risk, while literal references and declared
  paths remain deterministic fallback signals.

## Exact next action

Inspect V28 amounts repeated unchanged patches after failing checks and storage unavailable-import/policy-rejection/read loops. Both successful tasks completed immediately after passing checks; preserve the validated finish step. Address only demonstrated general quality blockers. The finish step and infrastructure qualification do not establish reproducible representative acceptance or the complete comparison matrix. Qualify any source change as a fresh cohort before further trials. Preserve prior roots and all model/security pins; no protected implementation injection, cap increase, M9 repeat or implicit cloud authorization.

## 2026-09-23 — M7 start

- Reread approved M7 objective, dependencies M2–M6, steps, validation, and
  acceptance. Required outcome: a scripted worker creates a Python file, runs
  a check, produces a candidate, integrates it, and emits a report.
- Repository audit: no M7 conductor/scheduler/operations/service files yet;
  M1–M6 source and tests remain untracked in the workspace. No code or
  architecture change made at this checkpoint.
- Planned files: `src/localforge/conductor/reducer.py`,
  `src/localforge/scheduler/scheduler.py`, `src/localforge/conductor/operations.py`,
  `src/localforge/conductor/service.py`, focused `tests/m7/*`, and this handoff.
- No pending processes. Next action: read the existing domain, persistence,
  repository, tool, worker, and verifier APIs before implementing derived
  readiness and atomic claims.

## 2026-09-23 — M7 plan and scheduler checkpoint

- Inspected M1 Task/Attempt/Project transitions, M2 `StateStore` CAS writes and
  `BEGIN IMMEDIATE`, M3 ID-derived worktree path and integration API, M5
  `PlanAction` validation, M6 verifier boundary, and protected path helpers.
- Added deterministic `PlanCompiler` mapping validated plan drafts to
  conductor-owned UUID4 task/dependency contracts. It rejects unknown checks,
  unsafe scopes, duplicate IDs, and negative priorities; `PlanAction` already
  rejects missing dependencies and cycles.
- Added derived readiness and `Scheduler.claim_ready` with capacity two,
  priority/ready-time/ID ordering, dependency integration gate, conservative
  write-scope lanes, and one SQLite transaction for task+attempt state.
  `ClaimInput` is an immutable, caller-prepared manifest/workspace ticket; the
  scheduler callback must be pure and must never do Git/model work in the
  transaction. Session-fenced completion decisions started in `reducer.py`.
- Commands in `D:\003-Work\007-Agentic_Handler`:
  `.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\m7`
  (`2 passed in 0.23s`), and Ruff check of new M7 files (pass after import
  autoformat). No pending process, no model/API calls, no architecture deviation.
- Next action: test competing claims and stale completion fences, then build
  AttemptCoordinator, integration sequencing, pause/cancel, and fake vertical
  slice. M7 remains `in_progress`; do not start M8.

## 2026-09-23 — M6 completion gate

- Final fixed-check live smoke: run `3b1c054c-8d55-4408-ad44-00a01d8694bb`
  passed `compileall`, `pytest`, and `ruff`; its host-validated mailbox and
  content-addressed stdout/stderr artifacts are under `build/m6-live-state`.
- Final isolation live run: `f95d343e-3949-4c96-8eb1-c348f45d12ed`, five
  guest tests passed. Host home/workspace/state DB and `.git` were unavailable;
  input was read-only; mailbox read/write and outbound connection failed.
  Its `cli.ndjson` records `list,start,list,exec,share,exec,stop,list`, and
  the host output held only `result.json`.
- Final resource live run: `8a88127a-592d-40b9-b755-0dd2281177d2` observed
  the configured memory/process limits, CPU load under the 10% job setting,
  four-second timeout, output truncation, and stopped process tree.
- Live tamper suite rejected source byte, runtime byte, request hash, policy
  hash, nonce, command descriptor, runner binary byte, and result hash changes.
  One-byte source/runtime/runner cases were rerun after tightening the fixture.
  Each run failed closed and its instance stopped; see
  `logs/m6-live-tamper.ndjson`.
- Final full regression command:
  `.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests`:
  `351 passed, 1 skipped in 111.04s`. The single skip is the known Windows
  physical-symlink privilege limitation. Focused M6: `19 passed in 0.96s`.
  Smoke script Ruff and compileall passed. Guest runner publish passed with
  pinned SHA-256 `534a8997a9d2b6668e6f397613108d190f29d54613ed03ea343d7d87c25cfcc4`.
- The only architecture deviation was the M6 mailbox isolation repair:
  the original guest ACL did not protect a writable host mapping. The mailbox
  is now unmapped during generated checks, then shared only after check jobs
  stop and filled by a hash-pinned exporter. No host fallback or model/API
  calls were used. M7 has not started.

## 2026-09-23 — post-reboot Sandbox CLI qualification

- The reboot completed at 01:13:38 local time; `WindowsSandbox.exe` launched
  and automatically installed MicrosoftWindows.WindowsSandbox 0.8.107.0.
- The executable alias is `C:\Users\PC\AppData\Local\Microsoft\WindowsApps\wsb.exe`;
  this build does not install `System32\wsb.exe`. `wsb --help` passed.
- `wsb list --raw` returned `{"WindowsSandboxEnvironments":[{"Id":"..."}]}`.
  The Sandbox opened solely to trigger the app update was stopped, and a
  subsequent list returned an empty inventory.
- Adapted the allowlisted CLI path and inventory parser to this observed
  Store version, and updated the live smoke preflight. Focused M6 tests:
  `18 passed in 1.45s`.
- No generated fixture code has run yet. The live smoke and security suite
  remain the release gate.

## 2026-09-23 — first live runner feedback

- Command: `.\.venv\Scripts\python.exe scripts\m6_live_smoke.py --runtime-root build\m6-runtime`.
  Preflight and staging passed; the disposable Sandbox started and produced a
  bounded `result.json`. Guest `compileall` and `pytest` passed; Ruff failed
  solely because the smoke fixture had too few blank lines before a function.
- The Store CLI 0.8.107.0 returned an empty body for successful `wsb stop --raw`,
  which the adapter initially rejected. The instance was nevertheless stopped
  and `wsb list --raw` was empty. Adapted only `stop` to accept the empty body,
  then require a fresh inventory proving the owned instance disappeared.
- Corrected the fixture spacing. Focused command
  `.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\m6`
  passed: `18 passed in 0.92s`. The second live smoke is pending as process
  session 1726; poll it before starting new work. No model/API calls.

- Session 1726 finished with all three guest checks passing and the owned
  Sandbox stopped, but host validation rejected the result hash. The observed
  runner JSON lacked each command's `schema_version: 1`; Python's strict model
  materialized the default before recomputing the hash. Added this required
  field to the C# runner. `scripts/build_guest_runner.ps1` succeeded and
  repinned `build/guest-runner/runner.sha256` to
  `c57287e903f2f4ca3d77da3a32706977ca1e88ed7a8c7468b8ce413dc60bc7f0`.
  Focused M6 tests passed `18 passed in 1.75s`; smoke script Ruff passed.
- Third live smoke (session 89711) passed: run
  `37296922-e44d-43ce-981d-9caa061844d5`, all `compileall`, `pytest`, and
  `ruff` checks exited 0; the verifier accepted the hash-bound mailbox and
  stored content-addressed output artifacts. `wsb list --raw` was empty after
  teardown. Next: run the M6 live security checklist, then full regression.

## 2026-09-23 — live mailbox isolation failure and authorized M6 repair

- Command: `.\.venv\Scripts\python.exe scripts\m6_live_smoke.py --runtime-root build\m6-runtime --security`.
  Live run `133c9192-5162-4175-aec0-54e4b9344165` attempted host-path,
  read-only input, mailbox, and network probes. The first, second, and fourth
  probes passed; the generated-code mailbox probe wrote `attack.txt` into the
  mapped host output. The host rejected the result (`workspace exceeds the
  file-count limit`), and `wsb list --raw` confirmed teardown. No sensitive
  host file was staged or read.
- Concrete security contradiction: a guest ACL on a writable mapped folder did
  not prevent the standard guest user from writing through the Sandbox share.
  Architecture deviation was stated in commentary before changes. Repair now
  implemented: output remains unmapped during generated-code execution; the
  runner writes a sealed result inside the guest, stops all check jobs, and
  then the adapter dynamically shares the host mailbox and invokes a second
  hash-pinned copy of the runner as the trusted exporter. Guest runner rebuild
  passed and is pinned to SHA-256
  `534a8997a9d2b6668e6f397613108d190f29d54613ed03ea343d7d87c25cfcc4`.
  Focused M6 tests: `18 passed in 0.94s`. The first live security rerun is
  complete: run `324f63ee-1661-45ee-90b4-db6d52fa2648` passed protected
  `compileall` and `pytest`. The guest isolation probes all passed (host home
  and workspace absent, `.git` absent, mapped input read-only, mailbox path
  unavailable during checks, outbound socket denied). The host accepted the
  exported hash-bound mailbox and `wsb list --raw` was empty after teardown.
  Continue with resource-limit and tamper cases before closing M6.

- Live resource command: `.\.venv\Scripts\python.exe scripts\m6_live_smoke.py --runtime-root build\m6-runtime --resource`.
  Run `34d17065-e522-4267-a085-803bdb00e8c2` passed its expected-failure
  assertions: 512 MiB process-memory allocation raised `MemoryError`, the
  four-process cap was observed, the child/grandchild check timed out at four
  seconds, stdout was explicitly truncated at 64 bytes, and the mailbox
  reported `process_tree_stopped: true`. CPU rate was configured at 10% in the
  bound request; this fixture does not measure scheduler throughput. Next:
  tamper cases and final full regression, then M6 status decision.

- Live source-tamper case passed: `--tamper source` changed one staged source
  file after the trusted snapshot was frozen. The guest refused to export a
  result, the host raised `SandboxProtocolError`, and the CLI inventory proved
  the disposable instance stopped. Remaining tamper cases are pending.

## 2026-09-23 — M6 feature enabled; restart handoff

- User authorized the Windows Sandbox installation and restart. Launched
  `scripts/enable_windows_sandbox.ps1` through UAC as an elevated PowerShell
  process. The helper exited and wrote `logs/m6-sandbox-feature.json`:
  `before=Disabled`, `after=Enabled`, `restart_needed=true`,
  `reboot_performed=false`. It changed only `Containers-DisposableClientVM`.
- Before reboot, `C:\Windows\System32\wsb.exe`, `Get-Command wsb.exe`,
  `Get-AppxPackage '*WindowsSandbox*'`, and Start-menu Sandbox discovery found
  no app or CLI. The Store-delivered CLI cannot be qualified yet.
- The offline runtime has CPython 3.12.12, pytest 8.3.5, Ruff 0.16.8, a
  3,699-entry inventory, and hash
  `612143e25609f9146ff3c2c66657877ecea19e4cad451624138aaa89ec377d09`.
  `scripts/m6_live_smoke.py` now verifies the full inventory against the
  manifest before opening a Sandbox. Its preflight reaches only the missing
  CLI check; no source fixture was staged or executed.
- Validation: `build/m6-runtime/python/python.exe -I -m pytest --version`
  returned `pytest 8.3.5`; `build/m6-runtime/ruff/ruff.exe --version`
  returned `ruff 0.16.8`. Ruff lint of both runtime/smoke scripts and Python
  compilation passed. Focused M6 pytest passed **17 tests in 0.93s**.
- Runtime build first omitted pytest's `py.py` shim; corrected and rebuilt.
  A host version probe produced one new bytecode cache file in the runtime;
  it was removed after path verification. The final inventory is unchanged
  from its manifest. No architecture deviation.
- `shutdown.exe /r /t 180 /c "LocalForge M6: complete Windows Sandbox
  feature installation"` exited 0 and scheduled a Windows restart in three
  minutes, without forced app termination. It can be cancelled with
  `shutdown /a` before it begins. After restart, install/upgrade the newer
  Sandbox app, qualify `wsb list --raw`, and run the live smoke/security suite.
  No M7.

## 2026-09-23 — M6 offline runtime and feature-enable checkpoint

- The user explicitly authorized enabling Windows Sandbox, obtaining its CLI,
  preparing the offline runtime, and running M6's live security gate. No
  architecture deviation. M7 remains unopened.
- Added `scripts/build_m6_runtime.py`, which copies the pinned workspace
  CPython 3.12.12 plus pytest 8.3.5 and four transitive dependencies checked
  against `uv.lock`. Initial validation found missing pytest shim `py.py`;
  the recipe was corrected and rebuilt. This is a local implementation fix.
- Downloaded the vendor's Ruff 0.16.8 x64 ZIP to the ignored workspace cache.
  Its SHA-256 matched the [release checksum](https://releases.astral.sh/github/ruff/releases/download/0.16.8/ruff-x86_64-pc-windows-msvc.zip.sha256):
  `7985e06caf14b0077cb68da41edbf812e1d9654fe4c144d72b71138e96350129`.
  The archive contains only `ruff.exe`; executable SHA-256:
  `22b93aa554f2c3ec969fa83c5d77da3d61a4a54c61cbca70f5eeec63eef28e48`.
- Offline image: `build/m6-runtime`, 3,699 files, 95,326,736 bytes,
  inventory hash `612143e25609f9146ff3c2c66657877ecea19e4cad451624138aaa89ec377d09`.
  Sibling manifest `build/m6-runtime-manifest.json` has SHA-256
  `4ef78ab376e86331bc8d165d479ef548e3acf6d77ee91842e112ae28942c64bf`.
  `python.exe -I -m pytest --version` returned `pytest 8.3.5`;
  `ruff.exe --version` returned `ruff 0.16.8`.
- Updated `scripts/m6_live_smoke.py` to check every runtime entry against the
  manifest and to run all three fixed checks by default. A host-side pytest
  version probe wrote one `py.py` bytecode cache file into the image;
  the exact extra file was identified and removed. A subsequent preflight
  passed runner/runtime attestation and stopped only at missing `wsb.exe`.
- Added `scripts/enable_windows_sandbox.ps1`. It requires an administrator
  token, enables only `Containers-DisposableClientVM` with `-NoRestart`, and
  records before/after state and reboot need in `logs/m6-sandbox-feature.json`.
  It performs no reboot itself. `Enable-WindowsOptionalFeature` supports all
  referenced parameters on this host.
- Current token is a medium-integrity member of Administrators marked deny-only;
  UAC elevation is required. `C:\Windows\System32\wsb.exe` is still absent.
  Feature change, Store upgrade, live smoke, and security suite remain pending.

## 2026-09-23 — M6 repeatable live-smoke handoff

- Milestone remains `in_progress`; no architecture deviation. The Windows
  Sandbox CLI is still absent at `C:\Windows\System32\wsb.exe`.
- Added `scripts/m6_live_smoke.py` and updated
  `docs/m6-sandbox-testing.md`. The script checks the CLI and pinned runner
  hash, inventories an explicitly supplied offline runtime, creates a trusted
  two-file Git fixture, exports only source bytes to a Git-free snapshot, and
  calls the real `Verifier`/`WindowsSandbox` path. It never runs fixture code
  on the host. The live path remains unqualified until `wsb` is available.
- Preflight command: `& .\.venv\Scripts\python.exe scripts\m6_live_smoke.py
  --runtime-root .tools\python`; blocked before staging with `Windows Sandbox
  CLI is absent at System32\wsb.exe; no host fallback`. `build/m6-live-state`
  was not created.
- `& .\.venv\Scripts\python.exe -m compileall -q scripts\m6_live_smoke.py
  src\localforge\sandbox src\localforge\verification` exited 0.
- Focused command: `& .\.venv\Scripts\python.exe -m pytest -q
  -p no:cacheprovider tests\m6` with normal temp access; **17 passed in 0.90s**.
- `localforge doctor` again reports the Sandbox feature inspection as requiring
  elevation and `wsb` missing. It reports no system .NET SDK because its trusted
  tool lookup excludes workspace executables; direct workspace SDK probe still
  shows 8.0.425. Published runner SHA-256 is unchanged:
  `afbc5dd6951dfb90acbcfd555a18795a573005ff11a7243d7a6c0aa9f501242a`.
- No Sandbox, model, or generated project process was started. Exact command
  outcomes are appended to `logs/m6-validation-2026-09-23.txt`.

## 2026-09-22 — M6 guest runner build and prerequisite checkpoint

- Milestone remains `in_progress`; no architecture deviation. M7 not started.
- Installed official .NET SDK 8.0.425 under ignored `.tools/dotnet` using
  `scripts/dotnet-install.ps1 -Channel 8.0 -InstallDir .tools/dotnet -NoPath`.
  Installer script SHA-256:
  `e8b873e18a81e5c4cd8ab69d84dac8fead291d50b3c44633cd7fddad709a13d6`.
- Added `src/localforge/sandbox/guest_runner/{LocalForge.GuestRunner.csproj,Native.cs,Program.cs}`.
  The fixed self-contained runner verifies request/policy/source/runtime hashes,
  copies source into guest-private storage, creates a standard local user,
  launches only approved commands through `CreateProcessAsUserW`, applies Job
  Object CPU/memory/process/kill-on-close limits, captures bounded pipes,
  denies the child mailbox access, and writes a nonce-bound capped result.
  These behaviors have been compiled and hash-tested, **not live-qualified**.
- Added `scripts/build_guest_runner.ps1`, `docs/m6-sandbox-testing.md`, and
  `tests/m6/test_guest_runner_hash.py`; updated `.gitignore` for .NET outputs
  and hardened Python artifact-directory checks. No real model/API calls.
- Build: `& .\scripts\build_guest_runner.ps1` from workspace, exit 0, about
  4.6 seconds on the final run. Executable:
  `build/guest-runner/LocalForge.GuestRunner.exe` (35,099,857 bytes), pinned
  SHA-256 `afbc5dd6951dfb90acbcfd555a18795a573005ff11a7243d7a6c0aa9f501242a`.
  The binary is ignored by Git; rebuild and read `runner.sha256` if missing.
- Focused validation: `& .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\m6`,
  exit 0, **17 passed in 0.91s** after the final test-only changes. Cross-language
  request/result canonical hashes and duplicate-key rejection run the fixed
  published executable in diagnostic mode without generated code. A fake CLI
  test now also validates the bound mailbox and owned-instance stop sequence.
- Full validation: `& .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests`,
  exit 0, **347 passed, 1 skipped in 90.18s** before the final test-only
  result-hash case; focused M6 was rerun afterward. The skipped physical
  symlink fixture lacks the host `SeCreateSymbolicLinkPrivilege` (`WinError 1314`).
- `python -m compileall -q` for changed Python modules/tests exited 0.
  `python -m ruff` was attempted and reported `No module named ruff`; Ruff
  is not in the current host `.venv`.
- Live gate blocked: `Get-WindowsOptionalFeature -Online -FeatureName
  Containers-DisposableClientVM` returned `requires elevation` even with
  approved command escalation. `wsb.exe` is absent. No feature change or
  reboot was attempted, and no Sandbox instance was started.
- Build command outputs and final process audit are copied to
  `logs/m6-validation-2026-09-22.txt`. Pending processes: none; the Roslyn
  server from publish was identified and stopped.

## 2026-09-22 — M6 host hardening checkpoint

- Milestone remains `in_progress`; no architecture deviation. M7 has not started.
- Host staging pins the guest runner to an externally supplied SHA-256 before
  creating a run directory. Result validation now rejects a guest error marker
  even if command records claim a pass.
- Added regression coverage for both conditions and for stopping an owned
  Sandbox instance when `wsb start` replies with malformed data. The latter
  uses a fake CLI and launches no guest or generated code.
- Command: `& .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\m6`
  with host temp-folder access. Result: **12 passed in 0.72s**.
- Restricted-token run of the same suite produced 6 passes and 4 setup errors:
  pytest could not list `C:\Users\PC\AppData\Local\Temp\pytest-of-PC`
  (`WinError 5`). This is a fixture temp ACL issue, not a test assertion failure.
- Files changed since the previous checkpoint: `src/localforge/sandbox/staging.py`,
  `src/localforge/sandbox/protocol.py`, `src/localforge/sandbox/windows.py`,
  `tests/m6/test_staging_verifier.py`, `tests/m6/test_protocol.py`, `progress.md`.
- Runner executable, live Sandbox smoke, and security suite are still pending.
  No Sandbox or model process was started by these tests.

## 2026-09-22 — M6 protocol checkpoint

- Milestone: M6. Status: `in_progress`; M0–M5 remain complete.
- Reread the approved M6, Sandbox/security, verification, and fake-test gates;
  inspected M1 verification results, M3 snapshot inventory and secure copy,
  M4 trusted checks, M5 cancellation, and host prerequisites.
- Created `src/localforge/sandbox/{__init__,protocol,fake}.py`, added typed
  Sandbox/verification errors in `src/localforge/errors.py`, and added
  `tests/m6/{__init__,test_protocol}.py`.
- The wire contracts bind run, operation, session, attempt, nonce, source,
  policy, runtime, runner, command sequence, timestamps, captured-output hashes,
  and request/result content hashes. Mailbox parsing rejects duplicate keys,
  malformed JSON, oversized documents, and invalid typed data. The scripted
  backend cannot execute code and validates each result against its request.
- Focused command: `& .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
  tests\m6\test_protocol.py`; exit 0, 6 passed in 0.18 seconds. The first run
  found strict Pydantic wire parsing errors; source and tests were corrected,
  then the focused suite passed. No pending process from that command.
- Platform probe: `dotnet --list-sdks` returned no SDK. `wsb.exe` and
  `WindowsSandbox.exe` are absent. Previous read-only feature probe reported
  `Containers-DisposableClientVM` disabled; the current restricted token could
  not repeat that CIM query (`Access denied`).
- Architecture deviations: none. The approved no-host-fallback rule remains.
- Real Sandbox smoke and guest isolation validation are pending; M6 is not
  accepted. No real model, Astra, or generated-code host execution occurred.
- Exact next action: implement the host Windows adapter and fixed guest runner,
  preserving the M3/M4 boundaries; validate with fakes, then resolve the SDK and
  Sandbox prerequisites and run the required live smoke/security suite.

## 2026-09-21 — M5 started

- Reread M5, the core `InferenceProvider` interface, execution data flow, local
  inference architecture, testing strategy, risk, and explicit exclusions.
- Inspected the final M1 `ContextBundle`, `AgentRun`, `ReviewResult`, `ModelUsage`,
  task/attempt contracts and the M4 `ToolRequest`, `ToolResult`, `ToolRegistry`,
  `ToolExecutor`, context renderer, and source/session fences.
- Confirmed each model turn must produce exactly one strict structured action;
  malformed, truncated, unknown, or extra actions fail closed. A worker may
  mutate only by asking the M4 broker to execute a typed tool request.
- Confirmed the OpenAI-compatible adapter targets `/v1/chat/completions`, while
  llama.cpp message/grammar details stay inside the provider adapter. M5 tests
  use scripted or injected transports and make no network/model call.
- Planned files: `src/localforge/models/{protocol,openai_compatible,llama,fake}.py`,
  `src/localforge/agents/{worker,reviewer,planner,prompts}.py`, package exports,
  narrowly required typed errors, M5 tests, and M5 contract/evidence scripts.
- Acceptance scope: scripted read, patch, check, and completion sequences;
  reviewer and planner outputs; exact audit records; malformed/truncated/unknown
  action rejection; timeout, cancellation, context overflow, and health failure.
- Architecture deviations: none.
- Cloud/model calls: none.
- Pending processes: none.
- Exact next action: define the provider-neutral schemas and cancellation
  semantics, then implement the scripted provider before the worker loop.

## 2026-09-20 — M4 started

- Reread M4, the context-engine design, the typed worker-tool contract, the
  verification-manifest boundary, and the implementation handoff.
- Inspected the M1 `Task`, `ContextBundle`, artifact, and validation-policy
  contracts plus the M3 `SnapshotManifest`, secure path, snapshot, and worktree
  interfaces.
- Confirmed the context source is the immutable M3 snapshot and must remain
  bound to `Task.base_sha` and `Attempt.base_sha`; advancing repository `HEAD`
  does not make that pinned source stale.
- Confirmed M4 `run_check` resolves only a trusted profile-owned command ID and
  hands the resolved request to an injected dispatcher. Host/Sandbox process
  execution remains M6 scope.
- Planned source files: `src/localforge/context/*`, `src/localforge/tools/*`,
  `src/localforge/profiles/python.py`, package exports, and narrowly required
  typed M4 failures. Planned tests: `tests/context/*` and `tests/tools/*`.
- Architecture deviations: none.
- Cloud/model calls: none.
- Pending processes: none.
- Exact next action: implement and test the source-tree verifier, budget
  accounting, Python symbol index, and deterministic context selection before
  beginning the tool broker.

## 2026-09-20 — M4 secure workspace hashing implemented

- Added a no-follow, handle-bound `read_verified_regular_file` primitive that
  rechecks file identity and optionally enforces manifest size/hash values.
- Added deterministic broker workspace inventory and source-tree hashing. It
  applies the M3 path policy, rejects reparse points and hardlinks, bounds file
  count/size/aggregate bytes, hides only a well-formed top-level worktree
  `.git` pointer, and can compare a workspace exactly with an M3 snapshot.
- Added focused canonical ordering, manifest equality, `.git` pointer, and
  hardlink tests.
- Restricted command
  `& .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\m4\test_workspace.py`
  exited 1 with three setup errors because the restricted token cannot inspect
  pytest's host temp root; no tests ran. The approved unrestricted rerun first
  found a Windows newline fixture mismatch, then passed: `3 passed in 0.14s`.
- Architecture deviations: none.
- Pending processes: none.
- Exact next action: complete and validate the context provider, then integrate
  the typed tool contracts with patch/read/search/list/diff/check execution.

## 2026-09-21 — M4 complete

- Milestone: M4 — context engine and typed tool broker.
- Status: `complete`. The implementation and all M4 acceptance checks pass.

### Files created or modified

- Context engine: `src/localforge/context/__init__.py`, `budget.py`, `bundle.py`,
  `provider.py`, `python_symbols.py`, and `selector.py`.
- Typed broker: `src/localforge/tools/__init__.py`, `contracts.py`, `executor.py`,
  `patches.py`, `registry.py`, and `workspace.py`.
- Trusted checks: `src/localforge/profiles/__init__.py` and `python.py`.
- Shared hardening: `src/localforge/errors.py`,
  `src/localforge/security/__init__.py`, and `security/paths.py`.
- Acceptance tooling: `scripts/export-m4-contracts.py` and
  `scripts/validate-m4.py`.
- Tests: every file under `tests/m4/` (`test_context_provider.py`,
  `test_public_api.py`, `test_python_profile.py`, `test_symbol_index.py`,
  `test_token_budget.py`, `test_tool_contracts.py`, `test_tool_executor.py`, and
  `test_workspace.py`).

### Behavior implemented

- Context comes only from the immutable M3 snapshot. Task, operation, attempt,
  revision, manifest, complete source tree, per-file content, and final bundle
  are hash bound and revalidated before return.
- Deterministic selection includes applicable untrusted `AGENTS.md` data,
  declared paths and symbols, static Python import closure, literal references,
  associated tests, scoped Python configuration, authorized test evidence,
  write-scope diffs, and the direct previous-attempt summary. Unrelated files
  and monorepo configuration are omitted.
- The rendered M5-facing JSON payload uses deterministic one-UTF-8-byte-per-token
  accounting plus explicit message/tool/result/history reserves. Required policy
  or instruction data fails closed if it cannot fit; optional items are admitted
  in stable order and audited by omission hash.
- Ripgrep is resolved outside the repository, identity checked around launch,
  invoked without a shell or repository config/ignore rules, output/time bounded,
  and cross-checked against verified snapshot bytes. Repository instructions are
  JSON-framed as untrusted data.
- The provider-neutral broker exposes exactly `read_file`, `search_code`,
  `list_directory`, `apply_patch`, `git_diff`, `git_status`, and `run_check`.
  Requests are bound to operation, session, attempt, and current source hash.
- Reads/search/list/status/diff operate on bounded verified workspace snapshots.
  Patches are whole-file, preimage-bound, write-scope limited, serialized, and
  transactional with identity-checked staging, backup, final scan, cleanup, and
  rollback. Backup bytes are rehashed immediately before cleanup; raced backup
  data is preserved rather than restored or deleted as trusted data.
- `run_check` accepts only an allowed trusted command ID and sends the resolved,
  manifest/policy-bound descriptor to an injected asynchronous dispatcher. M4
  contains no check executor, arbitrary command input, real inference, Sandbox,
  worker loop, or Astra call.

### Validation commands and results

- `& .\.venv\Scripts\python.exe -m compileall -q src tests scripts\export-m4-contracts.py scripts\validate-m4.py`:
  exit 0. A warning identified one inaccessible disposable test directory; it
  and all other M4 temp directories were subsequently removed with verified
  workspace-contained absolute paths.
- `& .\.venv\Scripts\python.exe -m pytest -q`: exit 0; `299 passed, 1 skipped`
  in 82.64 seconds. The skip is the already-recorded Windows symlink privilege.
- First `& .\.venv\Scripts\python.exe scripts\validate-m4.py`: exit 1, preserved
  at `logs/m4/20260920T200721061195Z`. One pre-existing M2 abrupt-process lock
  test encountered a transient Windows lock release; 298 passed, one failed,
  one skipped, while compile/contracts/lock/build/wheel smoke passed.
- Focused rerun
  `& .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\persistence\test_owner_lock.py::test_abrupt_holder_exit_releases_os_lock`:
  exit 0; one passed in 0.07 seconds. No source change was required.
- `& .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\m4\test_tool_executor.py`:
  exit 0; 17 passed in 1.04 seconds after the final backup-content cleanup race
  regression was added.
- Definitive `& .\.venv\Scripts\python.exe scripts\validate-m4.py`: exit 0.
  All seven recorded stages passed: compile, two contract exports, the full
  pytest suite, offline lock check, offline wheel build, and isolated wheel
  public-import smoke. JUnit: 301 collected, 300 passed, zero failed/errors,
  one expected skip. Exact argv, executable, cwd, environment, duration,
  stdout/stderr paths, exits, and pending-process checkpoints are in
  `logs/m4/20260920T201411313470Z/commands.json`.

### Acceptance evidence

- Final evidence directory: `logs/m4/20260920T201411313470Z`.
- `acceptance_passed`: true; `pending_processes`: empty.
- Deterministic contract exports are byte identical. Contract SHA-256:
  `df50992f1cfc9453bc2aee5b7c6d4ba6c92086c07a8658bcdf2eb529c8a74e48`.
- Seven-tool schema SHA-256:
  `d357cfd0ae04e046daacd9a77eb7ae9e0e71a9f4a9f901167eb52f7793f20260`.
- Python profile manifest SHA-256:
  `f17760595dffd6278b791f4f57ebcab96f4a9e091b4ba2fe7415250eb6ab0fda`;
  policy SHA-256:
  `f7503e9901f5274c435836f57e7d6720e1e818784a3771aa94286dd28058f5b8`.
- Built wheel: `localforge-0.1.0.dev0-py3-none-any.whl`; SHA-256:
  `ca60e4c7f2e97b9da3e3bd4be9d6e2ec6a86e78d33a776255f55504c82a232ce`.
  The isolated smoke imported the context, profile, and tool public APIs from
  this wheel and verified all seven tool names.
- Evidence manifest hashes are in
  `logs/m4/20260920T201411313470Z/sha256.json`; final summary SHA-256 is
  `68354e296fdac921975a2e7395fa5ffc067e6f58f9454229dfeebe3d672358fd`.
- Post-run process audit: no live `python`, `uv`, or `git` process.

### Deviations, known issues, and handoff

- Architecture deviations: none.
- Cloud/model calls: none.
- Remaining M4 issues: none. Dynamic imports remain the documented selection
  risk; callers can supply declared paths/symbols and literal references.
- Existing later-stage environment blocks remain unchanged: .NET SDK 8+ and
  Windows Sandbox for M6, and CUDA/CMake/model qualification for M8.
- Next approved milestone: M5 — local inference adapter and worker protocol.
- Exact next action: reread M5 and inspect the final M1/M4 boundaries before
  implementing provider-neutral request/response usage contracts, a scripted
  fake provider, and one-action structured worker/reviewer loops. Stop before
  any real inference, model installation, Astra call, or M6 execution backend.

## 2026-09-15 — M0 started

- User confirmed LocalForge and authorized implementation. The discarded BAAD wording is not a blocker.
- Read `implementation.md`, this file, and `docs/localforge-approved-plan.md`; there are no additional workspace instructions.
- `git init` succeeded (exit 0). No commits or worktrees have been created.
- Located Python 3.12.14 at `C:\Users\PC\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe`.
- `dotnet --info` reports runtimes only, no SDK. `vswhere` detects Visual Studio 2026 with C++ tools; CUDA compatibility has not been verified.
- Planned edits: package metadata/lock, minimal package entrypoint, read-only doctor, setup-check script, Windows guide, focused doctor tests, and local validation logs.
- Minimal `__init__.py`/`__main__.py` and packaging support are needed to run the approved `python -m localforge doctor` command. These are M0 plumbing, not M1 domain implementation.
- Architecture deviations: none.
- Pending processes: none.
- Exact next action: implement the fixed prerequisite probes, establish a local test environment, then run and log M0 validation. Do not enable OS features, install a driver, or download models through the doctor.

## 2026-09-15 — Checker implemented; toolchain validation in progress

- Added package entrypoints, `doctor.py`, the PowerShell evidence wrapper, Windows setup guide, and 39 focused tests. No later milestone modules exist.
- Pinned workspace uv 0.10.9 was installed after approved network access. `uv sync` generated `uv.lock` and installed pytest 8.3.5 plus locked dependencies.
- First restricted pytest run: 37 passed, two fixture errors caused by filesystem permissions. Approved unrestricted rerun: 39 passed in 1.15 seconds.
- First live report: `logs/m0/first-doctor.json`; exit 1, with explicit missing/permission-denied prerequisites. No false-ready result.
- Found that bundled Python 3.12.14 rewrites PATH at startup, hiding workspace uv. Bootstrapping a pinned standalone Python 3.12.12 under `.tools/python` so this project does not depend on that app behavior.
- uv sync restricted attempt failed with network os error 10061; approved retry succeeded. Standalone Python restricted download failed similarly; approved download is pending (exec session 84969).
- Architecture deviations: none. Runtime selection is a reversible M0 toolchain decision within Python 3.12+.
- Exact next action: finish standalone Python setup, resync .venv, run `scripts/validate-m0.py`, verify the PowerShell wrapper, and record results before any M1 work.

### Bootstrap command record

All commands ran in `D:\003-Work\007-Agentic_Handler`. Early bootstrap/test
stdout and stderr were captured in the session transcript only; no disk log is
claimed for those runs. Final validation will have durable per-command logs.

```powershell
git init
# Exit 0; no commit created.
& 'C:\Users\PC\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' -m pip --isolated install --index-url https://pypi.org/simple --target .tools/uv --cache-dir .cache/pip --disable-pip-version-check --no-warn-script-location uv==0.10.9
# Approved network retry: exit 0.
$env:UV_CACHE_DIR = Join-Path $PWD '.cache/uv'
& '.\.tools\uv\bin\uv.exe' sync --python 'C:\Users\PC\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' --no-python-downloads
# Restricted network attempt failed; approved retry: exit 0.
& .\.venv\Scripts\python.exe -m pytest -q
# Restricted run: exit 1 (37 pass, 2 fixture errors); approved retry: exit 0 (39 pass).
& '.\.tools\uv\bin\uv.exe' python install 3.12.12 --install-dir .tools/python --no-bin
# Restricted download: exit 1; approved retry session 84969 is pending at this checkpoint.
```

The `pytest-cache-files-*` folders left by the restricted test attempt are ignored
along with normal test caches. They are disposable test artifacts; no source was
deleted to resolve the permission error.

## 2026-09-16 — M0 complete

- Timestamp: final doctor capture `2026-09-15T19:52:58.286306+00:00`
  (`2026-09-16 00:52:58` Asia/Karachi).
- Milestone: M0 — prerequisite doctor and reproducible toolchain.
- Status: `complete`. Code acceptance passed; `environment_ready` is false because
  capabilities required only by M6/M8 are not installed or inspectable yet.

### Files created or modified

- `.gitignore`, `.python-version`, `pyproject.toml`, `uv.lock`
- `src/localforge/__init__.py`, `src/localforge/__main__.py`, `src/localforge/doctor.py`
- `scripts/install-check.ps1`, `scripts/validate-m0.py`
- `tests/test_doctor.py`
- `docs/setup-windows.md`, `docs/localforge-approved-plan.md`
- `implementation.md`, `progress.md`
- Ignored environment/evidence artifacts: `.tools/uv`, pinned Python 3.12.12,
  `.venv`, `.cache`, and `logs/m0`.

### Behavior implemented

- `python -m localforge doctor` emits one versioned JSON report with unique
  `pass`, `warn`, or `block` checks, actionable blocked results, UTC capture time,
  bounded raw evidence, and separate `development_ready`/`ready` decisions.
- Fixed, shell-free probes cover Python/project `.venv`, uv, Git, ripgrep, .NET
  SDK, CUDA, CMake, NVIDIA telemetry, MSVC, Windows Sandbox, virtualization, and
  `wsb`. Windows tool resolution excludes the repository/current directory;
  PowerShell and Visual Studio discovery use trusted fixed locations.
- Probe output is actively drained and capped. Timeouts kill the Windows process
  tree when possible and record termination. No installer, model, Sandbox run,
  worktree, scheduler, worker, supervisor, or cloud call was added.
- Validation checkpoints atomically record argv, executable, cwd, environment
  overrides, PID, start time, bounded log paths, duration, exit, truncation,
  termination, hashes, package output, and remaining processes.
- The PowerShell wrapper refuses evidence-directory reuse and preserves an
  interruption checkpoint. The CLI refuses report overwrite and returns clean
  usage errors for report I/O failures.

### Toolchain and commands

- Workspace uv: `0.10.9`; workspace Python: `3.12.12`; Git: `2.55.0.windows.5`;
  ripgrep: `15.2.0`.
- uv's Python downloader was interrupted/stalled three times. A resumable HTTPS
  download of the identical release archive succeeded. Local SHA-256
  `93bf8e8c05ede0077b197a29c99ebdaf253497f27190097494265150b4e70ba8`
  exactly matched the GitHub release API digest before extraction.
- `uv sync --locked --offline --python .tools/python/cpython-3.12.12-windows-x86_64-none/python.exe --no-python-downloads`: exit 0; recreated `.venv` and installed the six locked development packages.
- `python -m pytest -q`: one intermediate run exposed one access-denied wording
  bug (42 passed, 1 failed); after the fix, 43 passed. The final expanded suite is
  recorded below.
- PowerShell parser plus Python bytecode compilation: exit 0.
- `python scripts/validate-m0.py`: final exit 0. Exact fixed commands, executable
  paths, durations, and per-stream logs are in
  `logs/m0/20260915T195255914290Z/commands.json`.
- `scripts/install-check.ps1`: expected exit 1 because later prerequisites block;
  wrapper itself completed normally in 2079 ms with no timeout or pending PID.
  Evidence: `logs/m0/20260916-004809-206/manifest.json`.

### Acceptance results and artifacts

- Final suite: 45 passed in 1.29 s.
- Lock check: exit 0, offline.
- Wheel build: exit 0, offline. Repeated `SOURCE_DATE_EPOCH=0` builds produced the
  same wheel hash.
- Code acceptance: true. Development readiness: true. Overall environment
  readiness: false.
- Live check inventory: 14 checks — 7 pass, 2 warn, 5 block.
- Later-stage blocks: `dotnet`, `nvcc`, `cmake`, `windows_sandbox_feature`, `wsb`.
- Final evidence directory: `logs/m0/20260915T195255914290Z`.
- SHA-256: `doctor.json`
  `0f4c0d0ccf3e02abee468802cb158641d626f32af10bfe16d6b5e967be192990`;
  `commands.json`
  `3fba0e6b0e4f90e7b313e8a6957dcbdb5ca237c1535408c1b5111596bca8dc58`;
  `summary.json`
  `5ada7484c633064c4c4986828f228357ab59c30db21a00389b34f5a3d6c82478`;
  `tests.xml`
  `b803c176bcce7fabf834ee3b50ed506c37a3f57d70b5393792e7c11773f08f18`.
- Built wheel: `localforge-0.1.0.dev0-py3-none-any.whl`, SHA-256
  `bb47460cb20ee7e4116f4e50cd602b75056619b85cb081d87424cfed926a1424`.

### Deviations, pending work, and next action

- Architecture deviations: none.
- Pending processes: none. The stale exec-session references in the previous
  checkpoint are closed; a final process audit found no uv or Python process.
- Known later issues: install/verify M6 and M8 prerequisites only when those
  milestone contracts authorize it. The old partial uv download directories are
  ignored tool cache and are not used by `.venv`.
- Next approved milestone: M1 — configuration and domain schemas.
- Exact next action: restore the complete approved planning response, including
  M1's files, models, interfaces, acceptance tests, risks, and exclusions, into
  `docs/localforge-approved-plan.md`; then reread it before writing M1 code.

## 2026-09-16 — Approved plan restored; M1 started

- Recovered the original `<proposed_plan>` final response from
  `C:\Users\PC\.codex\sessions\2026\09\14\rollout-2026-09-14T03-42-06-01a09ce8-5e5a-7872-ac57-08ad47a6a3db_01a09cef-56eb-7781-b9e3-d6a8de99c7a7.jsonl`.
- Replaced the compressed workspace summary with the exact 70,090-character plan.
  Exact normalized text comparison passed. Restored file SHA-256:
  `A45E8FFB31131B0F12606A233CECC54937E5C647011C96A0217896DEFB78E302`.
- Reread M1 plus the repository structure, domain model, state machines, context
  limits, verification statuses, escalation packet limits, and canonical
  supervisor configuration.
- M1 requirements: versioned Pydantic models, canonical configuration,
  discriminated unions, UUID4 IDs, UTC timestamps, path-independent IDs,
  immutable SHA-256 fields, JSON round trips, and fail-closed validation for
  invalid states/enums, oversized fields, and malformed IDs.
- Planned files: `config.py`, `errors.py`, `serialization.py`, `domain/project.py`,
  `domain/task.py`, `domain/attempt.py`, `domain/execution.py`,
  `domain/supervisor.py`, `domain/events.py`, minimal CLI validation wiring, and
  focused `tests/unit` coverage. Add only the approved Pydantic dependency.
- Architecture deviations: none.
- Pending processes: none.
- Exact next action: add the pinned Pydantic dependency and implement the shared
  strict validation primitives before the concrete domain models.

## 2026-09-16 — M1 implementation checkpoint

- Milestone: M1 — foundation, configuration, and domain schemas.
- Status: `in_progress`; implementation and first acceptance capture pass, with
  one final contract audit and rerun remaining.
- Added the approved dependency `pydantic==2.13.5`; regenerated `uv.lock` and
  synchronized `.venv`. The initial restricted `uv lock` attempt failed because
  PyPI network access was denied; the approved network retry resolved 11 packages
  and installed the pinned dependency successfully.
- Added strict, frozen, schema-versioned contracts for settings, projects, tasks,
  task dependencies, attempts, context bundles, artifacts, agent runs,
  verification, local review, escalation packets, supervisor decisions, model
  usage, and events. IDs use UUID4 validation, wall times require UTC, content
  hashes require lowercase SHA-256, Git object IDs accept repository SHA-1 or
  SHA-256 formats, and persisted relative paths use canonical POSIX spelling.
- Added the approved project/task/attempt transition tables and fail-closed state
  invariants. Added provider and replan discriminated unions, deterministic JSON
  serialization/hashing, version rejection, bounded TOML loading, canonical
  defaults, and `localforge config validate`.
- Corrected `ContextBundle` after comparing the implementation with the approved
  plan: it now exposes the specified separate instruction, file, diff, test, and
  prior-attempt collections. This was an ordinary reversible implementation fix,
  not an architecture deviation.
- Added schema export and durable M1 validation scripts plus unit coverage for
  transitions, strict configuration, malformed IDs/hashes/paths, UTC timestamps,
  state invariants, immutable models, size caps, provider discrimination,
  canonical JSON round trips, verification truth, and supervisor replan bounds.
- First restricted full suite: 57 passed, 2 local fixture failures, 9 temp-folder
  permission errors. After fixture repair, an unrestricted run passed 68 tests.
  After the contract audit and added packet coverage, 70 tests passed.
- First durable acceptance evidence:
  `logs/m1/20260915T201642479820Z`; compile, schema export, full tests, offline
  lock check, and offline wheel build all exited 0. Wheel SHA-256:
  `1c985924ae9ed9e78ed41ee315a11d6da5f27211b4584ed76f5ef057b5a7a7ed`.
  No command output was truncated and no child process remains.
- Architecture deviations: none.
- Known disposable artifacts: restricted pytest attempts created inaccessible
  ignored cache/temp directories. They are not source or validation evidence.
- Exact next action: add a direct unknown-tag test for the replan discriminated
  union, rerun the complete durable M1 validator, audit its hashes and process
  state, then mark M1 complete if every acceptance command remains green.

## 2026-09-16 — M1 complete

- Milestone: M1 — foundation, configuration, and domain schemas.
- Status: `complete`. The milestone definition of done and all acceptance checks
  pass. M2 has not started.

### Files created or modified

- Dependency/package: `pyproject.toml`, `uv.lock`, `.gitignore`.
- Entry point and shared code: `src/localforge/__main__.py`,
  `src/localforge/config.py`, `src/localforge/errors.py`,
  `src/localforge/serialization.py`.
- Domain package: `src/localforge/domain/__init__.py`, `_base.py`, `project.py`,
  `task.py`, `attempt.py`, `execution.py`, `supervisor.py`, `events.py`.
- Validation: `tests/unit/test_config.py`, `test_domain.py`,
  `test_serialization.py`, `scripts/export-m1-schemas.py`,
  `scripts/validate-m1.py`.
- Handoff record: `progress.md`.

### Behavior and acceptance

- All persisted contracts are strict, frozen, reject extra fields, and declare
  `schema_version=1`. JSON schema export checks these properties for all eight
  major M1 models.
- Canonical UTF-8 JSON uses sorted keys, stable separators, non-finite-number
  rejection, version checking, and deterministic SHA-256 calculation.
- UUID4 IDs, UTC wall times, bounded structured data/text, canonical relative
  paths, absolute workspace paths, Git object IDs, Git refs, and immutable
  SHA-256 fields fail closed on malformed input.
- Project, task, and attempt lifecycle tables exactly encode the approved edges;
  terminal reopening and inconsistent state-specific evidence are rejected.
- Model endpoints and supervisor replan operations use discriminated unions;
  unknown provider, enum, and operation values are rejected.
- Context and escalation limits enforce deterministic token, collection, UTF-8
  byte, file-count, diff, failure-output, and visible-input bounds. Verification
  cannot report an overall pass while a required command failed.
- `localforge config validate <path>` loads at most 1 MiB of TOML and prints the
  normalized canonical document. It does not read credentials or invoke a model.

### Definitive validation record

- Evidence directory: `logs/m1/20260915T201909846853Z`.
- `python -m compileall -q src tests/unit`: exit 0, 63 ms.
- `python scripts/export-m1-schemas.py <evidence>/schemas.json`: exit 0,
  203 ms. Schema artifact SHA-256:
  `9fee892d1440db390d9ae0ed87584c4f895b5d646d7af9caa404592ef78fa877`.
- `python -m pytest -q --junitxml <evidence>/tests.xml`: exit 0, 70 passed in
  1.36 s. JUnit SHA-256:
  `e0886e3a8fa334aa3e4b031cd466abfefe57d2f169f4bca439804fb492c40e0c`.
- `uv lock --check --offline`: exit 0, 15 ms.
- `uv build --wheel --offline`: exit 0, 938 ms.
- Wheel: `localforge-0.1.0.dev0-py3-none-any.whl`; SHA-256:
  `a18b254bfdccc5b60d550d7e5103e54fdbc74aeb34c1631059bcba97e20fc6a8`.
- `commands.json` SHA-256:
  `80c88d315f4a1681bd71008b518cea9c51455e28effc598ccfb0594cc6808095`;
  `summary.json` SHA-256:
  `2eda484088fb4455416119e466818b750a25922acb7e68e5c3011a05ca888926`.
- No final output was truncated. Pending validator child processes: none. A live
  post-validation audit found no workspace Python or uv process.

### Deviations, known issues, and next action

- Architecture deviations: none.
- Local implementation repairs: corrected two test fixtures; restored the exact
  approved `ContextBundle` collection shape during contract audit; added missing
  direct replan discriminator and escalation byte-limit coverage.
- Known issues: restricted pytest attempts left inaccessible ignored temporary
  directories; they do not affect source, the unrestricted acceptance run, or
  artifacts. M0's later-stage toolchain blocks remain deferred to M6/M8.
- Repository status: the bootstrap repository still has no commit and all source
  remains untracked, consistent with the prior checkpoint. No Git mutation beyond
  the original M0 `git init` occurred.
- Next approved milestone: M2 — SQLite persistence and conductor ownership.
- Exact next action: reread the M2 contract, inspect Python 3.12 SQLite/Windows
  locking capabilities, then implement the initial migration and transaction
  boundary for `SQLiteStore` before owner-lock or event-appender work.

## 2026-09-16 — M2 started

- Milestone: M2 — SQLite persistence and conductor ownership.
- Status: `in_progress`.
- Reread the approved database schema, conductor ownership boundary, state
  fencing rules, budget reservation behavior, event inventory, persistence test
  matrix, M2 validation/acceptance criteria, risks, and exclusions.
- Inspected the complete M1 source/test tree and confirmed no pending Python or
  uv process. Repository source remains untracked; no Git mutation is needed.
- Runtime choice: use Python 3.12's standard `sqlite3` with explicit
  `BEGIN IMMEDIATE`, WAL, `synchronous=FULL`, foreign keys, bounded busy timeout,
  a private serialized writer connection, and independent read-only connections.
  No new dependency is required.
- Architecture deviation proposed and applied: add optimistic `version` to the
  `Attempt` contract and persistence row. The approved state-machine rule
  requires expected entity versions for all transitions, but both listed
  `Attempt` field sets omitted it. Cost is one model field, one schema column,
  and tests; there is no existing persistent data to migrate.
- Planned files: `persistence/sqlite.py`, `persistence/migrations.py`,
  `persistence/store.py`, `conductor/owner_lock.py`,
  `observability/events.py`, package initializers, focused `tests/persistence`,
  and the M2 validation recorder. Modify `domain/attempt.py` only for the recorded
  version-field correction.
- Not in scope: task execution, scheduler behavior, Git/worktrees, inference,
  Sandbox, MCP, or a working named-pipe server.
- Pending processes: none.
- Exact next action: implement the versioned initial SQLite migration and the
  serialized `Transaction`/read-only connection boundary, then validate WAL,
  foreign keys, rollback, concurrent read visibility, and write serialization.

## 2026-09-17 — M2 implementation checkpoint

- Milestone: M2 — SQLite persistence and conductor ownership.
- Status: `in_progress`; implementation and focused hardening are complete. A
  final independent audit and durable acceptance capture remain before the M2
  boundary can be marked complete.
- Implemented schema version 1 for projects, tasks, dependency edges, attempts,
  agent/tool/model calls, budget reservations, verification, integrations,
  escalations, artifacts, events, and migration history. Direct project-child
  foreign keys use retention-safe `RESTRICT` behavior; composite keys prevent
  cross-project task associations and cross-task attempt associations.
- Implemented a private serialized SQLite writer using `BEGIN IMMEDIATE`, WAL,
  `synchronous=FULL`, foreign keys, a bounded busy timeout, read-only status
  connections, consistent multi-query read snapshots, optimistic entity
  versions, attempt session fencing, and thread-bound transaction objects.
- Implemented typed `StateStore` writes that can join an existing transaction so
  a state transition and audit event commit or roll back together. Project plan
  content/version/hash update atomically. Entity ownership, provenance, and
  creation fields cannot be rewritten by ordinary saves.
- Implemented conductor state-root ownership with an in-process canonical-root
  guard plus an OS byte-range lock, diagnostic owner record, and deterministic
  current-user named-pipe placeholder. PID data remains diagnostic only. Lock
  contention and storage/I/O failures have distinct typed errors.
- Implemented monotonic persisted events and atomic budget reservations. Budget
  time buckets come from an injected trusted UTC clock; project call/cost,
  global daily cost, and per-call token caps fail closed. Reservation retries
  are idempotent only when all caller-controlled reservation fields match.
- Added transaction, rollback, busy-timeout, read-during-write, serialization,
  owner-lock, abrupt-process, race, restart, foreign-key, event ordering,
  budget-boundary, plan-atomicity, provenance, and model-call linkage tests.
- Full suite after hardening: `108 passed in 2.47s`. A later restricted focused
  run compiled successfully but its tests could not access pytest's user temp
  root; this is the known sandbox-only fixture issue. The already-authorized
  unrestricted full run is definitive and passed.
- Architecture deviation: the previously recorded `Attempt.version` addition is
  the only deviation. No further architecture changes were made.
- Interface implementation decision: M2 keeps SQLite methods synchronous and
  short. The later asynchronous conductor can call them through its reducer or
  an adapter in M7; no fake async layer was added to persistence.
- Dependencies added: none. Cloud/model calls performed: none.
- Pending processes: none from the completed test runs.
- Exact next action: finish the independent M2 audit, create the schema evidence
  exporter and `scripts/validate-m2.py`, run the durable compile/schema/full-test/
  offline-lock/offline-wheel validation, audit hashes and live processes, then
  mark M2 complete only if every command passes.

## 2026-09-17 — M2 complete

- Milestone: M2 — SQLite persistence and conductor ownership.
- Status: `complete`. The M2 definition of done and all acceptance checks pass.
  M3 has not started.

### Files created or modified

- Persistence: `src/localforge/persistence/__init__.py`, `migrations.py`,
  `sqlite.py`, and `store.py`.
- Ownership and events: `src/localforge/conductor/__init__.py`, `owner_lock.py`,
  `src/localforge/observability/__init__.py`, and `events.py`.
- Domain correction: `src/localforge/domain/attempt.py` adds the recorded
  optimistic `version` field.
- Tests: `tests/persistence/conftest.py`, `test_sqlite.py`, `test_store.py`,
  `test_events_budget.py`, and `test_owner_lock.py`.
- Validation and handoff: `scripts/export-m2-schema.py`,
  `scripts/validate-m2.py`, `.gitignore`, and `progress.md`.
- Generated ignored evidence: `logs/m2/20260916T220656654773Z`.

### Behavior and acceptance

- Schema version 1 persists every approved M2 record with strict tables,
  foreign keys, association constraints, indexes, optimistic versions, task
  timestamps, one-live-attempt enforcement, and retained project history.
- `SQLiteStore` uses WAL, `synchronous=FULL`, foreign keys, a 5-second default
  busy timeout, one serialized private writer, `BEGIN IMMEDIATE`, thread-bound
  transactions, and independent query-only readers. Related reads use one WAL
  snapshot.
- Typed state mutations can join a caller-owned transaction, allowing state and
  event changes to commit or roll back atomically. Stale versions, wrong attempt
  sessions, cross-store transactions, rewritten identity/provenance, and
  mismatched project/task/attempt associations fail closed.
- Project plan JSON, plan version, and architecture hash update atomically.
  Budget reservations use trusted UTC time, enforce per-call token, project
  call/cost, and global daily cost caps inside the write transaction, and return
  an existing reservation only for an exact idempotent retry.
- The state-root owner combines a canonical in-process guard with an OS lock.
  Two owners cannot start, abrupt process exit releases the OS lock, diagnostics
  are informational, and non-contention I/O failures remain distinguishable.
  The current-user named-pipe value is explicitly a placeholder for M10.
- Monotonic event sequences survive restart and remain unique under concurrent
  writers. Read-only status observes committed snapshots while a write is open,
  and all writes are serialized.

### Definitive validation record

- Evidence directory: `logs/m2/20260916T220656654773Z`.
- `python -m compileall -q src tests/persistence scripts/export-m2-schema.py
  scripts/validate-m2.py`: exit 0, 62 ms.
- `python scripts/export-m2-schema.py <evidence>/schema.json
  <evidence>/schema-state`: exit 0, 219 ms. SQLite integrity is `ok`; schema
  version 1 contains 14 application tables and 10 explicit indexes; foreign
  keys are enabled, journal mode is WAL, and synchronous mode is FULL.
- `python -m pytest -q --junitxml <evidence>/tests.xml`: exit 0, 108 passed in
  2.39 s (validator duration 2,594 ms), with zero failures, errors, or skips.
- `uv lock --check --offline`: exit 0, 31 ms.
- `uv build --wheel --offline`: exit 0, 1,078 ms.
- Wheel: `localforge-0.1.0.dev0-py3-none-any.whl`; SHA-256:
  `df0e2fcdc116c4ce9ec91df126289878bd758971b31c9c878dc3f4850e172e7c`.
- Evidence SHA-256: `commands.json`
  `eee0c7107f559fabdfa9ff5b5973212d0d8572e18068fd76f759f1cc0588282e`;
  `summary.json`
  `015206b5533b583bd2e40aef601728fa1d36f2f8cc75dd5f27e8273485f00488`;
  `schema.json`
  `7f754287b969d3bd21bed9ba46d06d0c31caaf611d2cbe589cc1eb2055d9b868`;
  `tests.xml`
  `bcd4060fc64c05844d7d6f2f21fbd8dea5ffd8b7920c533d01ac53cbef80e689`;
  probe database
  `1c64e8069e83f5633dfbb5be2853871af2675c8ce3647a3facc18ab38d7c2878`.
- A read-only post-validation audit recomputed every evidence hash with no
  mismatch, found no workspace Python or uv process, and confirmed the validator
  recorded no pending child process. No command output was truncated.
- The earlier successful capture `logs/m2/20260916T220613870909Z` is superseded:
  its commands passed, but its first JUnit summary parser read the container node
  and reported zero tests. The parser was corrected before the definitive run.

### Deviations, known issues, and next action

- Architecture deviation: `Attempt.version` was added because the approved
  universal expected-version rule contradicted the listed attempt fields. This
  was proposed and recorded before implementation. No other architecture
  deviation occurred.
- Ordinary implementation decisions: project history uses restrictive deletion
  semantics; SQLite operations remain synchronous and short for later use by the
  conductor reducer; integer micro-USD values avoid floating-point budget drift.
- Dependencies added in M2: none. Real Astra/API calls: none.
- Known issues: actual named-pipe server/SID DACL work remains in M10 as planned;
  async conductor adaptation remains in M7. Restricted pytest attempts left
  inaccessible ignored temporary directories, but no live process or source
  state depends on them. M0's later M6/M8 toolchain blocks remain deferred.
- Repository state: bootstrap source is still untracked and no Git mutation was
  performed during M2.
- Next approved milestone: M3 — repository manager and secure exchange.
- Exact next action: reread M3's clean-admission, Windows path-attack, worktree,
  manifest, flattened-candidate, integration-intent, and conditional-ref-update
  requirements; inspect the installed Git capabilities; then implement the
  path-security and clean-repository admission layer with its attack fixtures
  before creating worktrees or publishing refs.

## 2026-09-18 — M3 started

- Milestone: M3 — repository manager and secure exchange.
- Status: `in_progress`.
- Reread the approved repository admission, Git/worktree, exchange, path policy,
  integration publication, crash-recovery, testing, M3 acceptance, risk, and
  exclusion sections. Verified the M2 handoff and persistence schema first.
- Host Git is `2.55.0.windows.5`. Required plumbing is available: no-checkout
  locked worktrees, raw blob/tree operations, `merge-tree --write-tree`, and
  conditional `update-ref`.
- Scope: clean or explicitly-created repositories; ID-derived conductor
  worktrees; Git-free snapshots; strict manifests; Windows path and filesystem
  attacks; bounded staged imports; one-parent flattened candidates; verified
  integration trials; durable READY intents; CAS publication; crash recovery.
- Not in scope: model calls, worker loops, generated-code execution, a real
  Sandbox, or the real verifier.
- Verification seam: M3 requires a strict attestation bound to the trial commit
  and exact tree. Tests use a deterministic fake; M6 will provide the real
  verifier without changing publication semantics.
- Freeze seam: M3 requires a frozen handoff, performs defensive file-identity
  checks, conductor-owned copying, hashing, and re-enumeration. M6 will stop the
  Sandbox process tree before invoking this boundary.
- Git security decision: content operations use raw blobs/trees and a trusted
  scratch Git directory backed by the admitted object database. Worktree add is
  no-checkout with trusted empty hooks; no `git add`, checkout, cherry-pick, or
  repository-defined filter/merge driver handles untrusted content.
- Conservative reversible exchange defaults: 10,000 files, 16 MiB per file,
  256 MiB total, and 4 MiB manifest. These are typed policy values because the
  approved plan requires hard limits but does not specify numeric values.
- Architecture deviations: none proposed.
- Dependencies to add: none. Cloud/model calls planned: none.
- Pending processes: none.
- Exact next action: implement `security/paths.py` and the sanitized Git/runtime
  boundary, then pass lexical path, filesystem attack, clean/dirty admission,
  and malicious hook/filter tests before starting worktree/exchange code.

## 2026-09-19 — M3 secure exchange and candidate checkpoint

- Milestone: M3 — repository manager and secure exchange.
- Status: `in_progress`; admission, path policy, attempt worktrees, Git-free
  exchange, and flattened candidates are implemented and focused tests pass.
- Added a sanitized argv-only Git runner with trusted native executable lookup,
  per-process empty template/nonexistent hooks paths, system/global config and
  replace-object suppression, bounded aggregate output, deadline-bound stdin,
  and process-tree termination.
- Repository admission now rejects dirty, conflicted, locked, sparse,
  assume-unchanged, bare, non-root, symbolic-ref, checked-out authoritative-ref,
  unmarked-runtime, hook/template, alternates, and unsafe-ref cases. It supports
  explicit empty initialization and persisted initial/tip resume without
  modifying the user's index.
- Path and exchange validation reject Windows device/ADS/alias syntax,
  non-NFC and overlong UTF-16 components, case collisions, file-prefix
  collisions, links/reparse points/hardlinks, path escape, inventory/hash/size
  mismatch, write-scope escape, and observed mutation. Secure reads pin the
  trusted ancestor chain and bind the opened file handle to its final path.
- Attempt worktrees use UUID-derived paths, detached/no-checkout locked Git
  worktrees, hashed ownership markers, and raw blob materialization. Snapshots
  contain no Git metadata. Imports copy a complete frozen manifest into a new
  conductor-owned staging directory and re-enumerate both sides.
- Candidate construction hashes raw staged bytes with `--no-filters`, writes an
  exact private index/tree, verifies every path/mode/length/SHA-256, creates one
  commit whose sole parent is the original task base, and conditionally creates
  a UUID-derived private ref. Cumulative repair trees retain earlier edits.
- Added durable typed integration intent/state storage and ordered dependency
  reads. The publication/recovery service is implemented; its full fault suite
  is the remaining M3 functional gate.
- Focused results so far: path/admission/worktree/exchange `64 passed, 1 skipped`
  (symlink creation privilege unavailable); candidate `4 passed`; integration
  store plus candidate/Git-hardening aggregate `20 passed`; Git-hardening alone
  `10 passed`; persistence regression `38 passed` in the delegated audit.
- Commands above used `.venv\\Scripts\\python.exe -m pytest` with isolated
  workspace `--basetemp`; unrestricted execution was required only for the
  known Windows test-token ACL. Compile checks pass. Durable M3 evidence has not
  yet been captured; final commands will be recorded by `scripts/validate-m3.py`.
- Architecture deviations: none. Reversible numeric exchange defaults remain
  10,000 files, 16 MiB/file, 256 MiB total, and 4 MiB manifest.
- Dependencies added: none. Cloud/Astra calls: none. Pending processes: none.
- Exact next action: execute and fix the integration publisher fault-injection
  suite, then run the cross-suite regression and independent security audit
  before writing the durable M3 validator and final evidence capture.

## 2026-09-20 — M3 complete

- Milestone: M3 — repository manager and secure exchange.
- Status: `complete`. The M3 definition of done and all recorded acceptance
  gates pass. M4 has not started.

### Files created or modified

- Repository and Git boundary: `src/localforge/repository/__init__.py`,
  `_git.py`, `manager.py`, `worktrees.py`, `exchange.py`, and `integration.py`.
- Path boundary and errors: `src/localforge/security/__init__.py`, `paths.py`,
  and `src/localforge/errors.py`.
- Persistence seam: `src/localforge/persistence/store.py` adds ordered,
  transaction-aware dependency reads used during integration transitions.
- M3 tests: `tests/repository/conftest.py`, `test_admission.py`,
  `test_git_hardening.py`, `test_paths.py`, `test_worktrees_exchange.py`,
  `test_worktree_recovery.py`, `test_candidate.py`,
  `test_integration_store.py`, and `test_integration_publisher.py`.
- Cross-suite collection repairs: `tests/persistence/test_store.py` and
  `tests/persistence/test_events_budget.py`.
- Validation and handoff: `scripts/export-m3-contracts.py`,
  `scripts/validate-m3.py`, `.gitignore`, and `progress.md`.
- Generated ignored evidence:
  `logs/m3/20260920T095245242429Z`.

### Behavior and acceptance

- Repository admission uses an argv-only bounded Git runner resolved outside
  the repository/state roots. It removes inherited Git variables, disables
  prompts, hooks, global/system config and replace objects, uses a verified
  empty template and scratch repository, preserves the user's index, requires
  a clean root worktree, validates persisted resume SHAs, and checks that the
  authoritative ref is direct and unchecked out before any ref mutation.
- Attempt worktrees use only UUID-derived names, detached/no-checkout locked
  registrations, hashed ownership markers, and raw blob materialization. The
  marker records the materialization boundary. A marker-owned partial creation
  is quarantined and recreated on retry; reopening a completed workspace keeps
  worker edits intact.
- Worktree export validates the registered top-level `.git` pointer and
  backlink without copying Git metadata. It captures additions, modifications,
  and deletions through handle-verified copies, detects source races, preserves
  trusted `100755` modes for existing Git paths, and assigns deterministic
  `100644` mode to new paths.
- Exchange paths reject traversal, Windows aliases/device names, ADS, case and
  Unicode collisions, file-prefix collisions, symlinks, junctions/reparse
  points, hardlinks, unexpected/empty directories, scope escape, and mutation.
  Lazy physical inventory enforces file/directory count, per-file size and
  aggregate size while scanning. Idempotent import revalidates the exchange
  source before reusing conductor-owned staging bytes.
- Candidate construction writes raw blobs with filters disabled, builds and
  verifies an exact complete tree in a private index, creates one conditional
  private candidate ref, and always gives the candidate commit the original
  task base as its sole parent. The cumulative test now starts repair two from
  repair one's candidate, carries the prior tree automatically, adds the next
  edit, and flattens the result onto the original task base.
- Integration stores immutable provenance and optimistic lifecycle state.
  Publication validates the persisted project/task/attempt, candidate ref,
  commit/tree/parent and source-manifest hash; creates a direct or merged
  single-parent trial; accepts only an exact typed verification attestation;
  commits READY intent/event before conditional ref publication; and atomically
  finalizes integration state, task, project tip and event.
- Recovery finalizes a ref already at the durable trial, revalidates and
  replays when the ref remains at the durable old SHA, and stops if it matches
  neither. Published retries revalidate provenance and database/ref agreement.
  A new operation against an already integrated task is rejected before it can
  move the known-good ref. Conflict and verification failure leave that ref
  unchanged and return the task to pending.
- Final audit fixes closed worktree-output omission, idempotent source reuse,
  exchange-root junction resolution, unbounded/silent inventory traversal,
  Windows executable-mode loss, partial-worktree retry, checked-out-ref
  mutation ordering, published-retry provenance, source-manifest binding, and
  duplicate-operation publication.

### Definitive validation record

- Working directory for every command:
  `D:\003-Work\007-Agentic_Handler`.
- Outer command: `& .\.venv\Scripts\python.exe scripts\validate-m3.py`;
  exit 0. It ran outside the restricted test token because that token cannot
  read pytest's existing Windows temporary directory.
- Evidence directory: `logs/m3/20260920T095245242429Z`.
- Compile command: exit 0 in 109 ms; it compiled `src`, unit/persistence/M3
  repository tests, and both M3 evidence scripts.
- Contract export: exit 0 in 328 ms. It emitted 11 JSON schemas, the transition
  table, Git/Python runtime evidence, exchange limits, and 12 fixed path attacks;
  every attack produced `PathSecurityError`.
- Full pytest command: exit 0 in 93,828 ms; 227 collected, 226 passed, one
  skipped, zero failed, zero errored. The skip is the OS symlink-creation
  privilege fixture; the nonprivileged Git symlink-tree test passes.
- `uv lock --check --offline`: exit 0 in 797 ms; 11 packages resolved from the
  existing offline state.
- `uv build --wheel --offline`: exit 0 in 2,360 ms. One 75,119-byte wheel was
  produced: `localforge-0.1.0.dev0-py3-none-any.whl`.
- No stdout/stderr stream was truncated. All five child commands have durable
  argv, executable, cwd, start/finish, timeout, exit, duration and log paths in
  `commands.json`. The validator recorded no pending process.
- A read-only post-run audit recomputed all 16 recorded evidence hashes with
  zero mismatches and found zero live workspace `python`, `uv`, or `git`
  processes.
- SHA-256: `commands.json`
  `860cb1fd4d064be312e653e78ffef789b1db614610960a0facd9bb1e3d7b7319`;
  `summary.json`
  `b3f084e874896ae070af91149fc9965a226171cb7ef4e81a11ad5bdbf4fe2d3c`;
  `contracts.json`
  `be238cb80da7d168afeba207a94666e5b4e8480f1da0f22217c4c69c6fdb4f3e`;
  `tests.xml`
  `b46cf93378f2d02fd3edaaaf99d50169ea7d47b2ca7705e6c70f87d671d286cd`;
  wheel
  `88fe429c6387b05fd8278bbe1513c0ee06930703089b7f45d4b88e76eb784a1b`.

### Deviations, known issues, and next action

- Architecture deviations: none. The approved architecture remains the source
  of truth.
- Ordinary reversible decisions: exchange defaults are 10,000 files, 16 MiB
  per file, 256 MiB total and a 4 MiB manifest; new Windows worktree paths
  default to Git mode `100644`; incomplete marker-owned worktrees are retained
  under an ID-derived quarantine path.
- Dependencies added in M3: none. Real model, cloud, and Astra calls: none. The
  integration verifier is a strict injected attestation seam exercised with a
  deterministic fake; M6 supplies the real trusted verifier as approved.
- Pending processes: none. Repository state: implementation source remains
  untracked, with no implementation commit or persistent test worktree.
- Known issues: the host cannot create an actual symlink without privilege, so
  one fixture skips; equivalent rejection paths execute as described above.
  The previously recorded .NET/Windows Sandbox and M8 toolchain prerequisites
  remain deferred to their approved milestones.
- Next approved milestone: M4 — context engine and typed tool broker.
- Exact next action: reread M4's context-selection, source-hash, token-budget,
  typed-tool, write-scope, patch, and trusted-check requirements; inspect the M1
  domain contracts and M3 snapshot/worktree interfaces; then implement the
  source-hash-bound context contracts and deterministic tree/instruction/import/
  test selection with budget and stale-source tests before implementing the
  typed tool broker. Do not start M5 inference, M6 Sandbox work, Astra, or MCP.

## 2026-09-21 — M5 complete

- Milestone: M5 — local inference adapter and worker protocol.
- Status: `complete`. The M5 definition of done and every recorded acceptance
  gate pass. M6 has not started.

### Files created or modified

- Provider contracts and adapters: `src/localforge/models/__init__.py`,
  `protocol.py`, `fake.py`, `openai_compatible.py`, and `llama.py`.
- Agent protocols: `src/localforge/agents/__init__.py`, `prompts.py`,
  `worker.py`, `reviewer.py`, and `planner.py`.
- Typed failures: `src/localforge/errors.py`.
- M5 tests: `tests/m5/__init__.py`, `conftest.py`, `test_protocol.py`,
  `test_provider.py`, `test_reviewer_planner.py`, and `test_worker.py`.
- Validation and evidence tooling: `scripts/export-m5-contracts.py`,
  `scripts/validate-m5.py`, and this progress record.
- Generated ignored evidence: `logs/m5/20260920T205607050597Z`.

### Behavior implemented

- A provider-neutral `InferenceProvider` uses strict, immutable request,
  response, health, usage, message, and audit contracts. Requests bind the
  operation, session/attempt where applicable, source/context hashes, prompt
  version, provider/model identity, token limits, timeout, and JSON schema.
- Worker, reviewer, and planner output parsers accept one role-specific JSON
  action and reject malformed, truncated, duplicate-key, unknown, extra,
  cyclic, unsafe-path, or untrusted-check output before it can take effect.
- `WorkerSession` performs a bounded one-action-per-turn loop. The model has no
  filesystem, process, network, Git, database, or state mutation capability;
  every read, search, patch, diff, status, and check goes through the existing
  M4 typed broker with current operation/session/attempt/source fencing.
- Every accepted request, response, parsed action, tool request, and tool result
  is hash-bound in `ModelExchangeAudit`. Failure records classify rejection,
  timeout, cancellation, and provider errors. Accepted tool records prove the
  exact action arguments and all request identity/source bindings.
- Cooperative token cancellation, direct asyncio task cancellation, and
  deadlines cancel and drain the inner operation. Health, response identity,
  usage identity, cache accounting, prompt/history size, and turn limits fail
  closed.
- The deterministic fake provider supports scripted responses, errors, delays,
  usage, health, cancellation, and exhaustion assertions. Tests exercise the
  complete read/patch/check/completion sequence without a real model or network.
- The OpenAI-compatible adapter maps neutral contracts to non-streaming
  `/v1/chat/completions` structured JSON requests and parses exact usage fields.
  The llama.cpp specialization requires literal loopback HTTP and a header-safe
  bearer token. Its process and model lifecycle remain M8 scope.
- Reviewer output becomes a source-bound `ReviewResult` and cannot expand the
  task write scope. Planner output remains a proposal, validates a finite DAG,
  secure scopes, and trusted check IDs, and performs no state mutation.
- Prompt construction keeps trusted policy and tool schemas separate from
  JSON-framed untrusted repository/model evidence. Exact canonical UTF-8 bytes
  provide a conservative deterministic input estimate.
- The request message cap is 512, matching the complete 256-turn worker bound;
  a 65-turn regression crosses the former 128-message boundary.

### Validation commands and results

- Focused command
  `& .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\m5`:
  exit 0; 32 passed in 0.71 seconds after the final message-bound regression.
- First durable `scripts\validate-m5.py` capture at
  `logs/m5/20260920T205151900030Z`: contracts, lock, build, and wheel smoke
  passed; the full suite had the known transient M2 Windows lock-release race.
  Its isolated rerun passed (`1 passed in 0.07s`) with no source change.
- A superseded successful capture at `20260920T205346515946Z` passed before the
  final message-bound correction. It is retained as evidence but is not the
  definitive M5 record.
- Definitive command
  `& .\.venv\Scripts\python.exe scripts\validate-m5.py`: exit 0. All seven
  stages passed: compile, two contract exports, full pytest, offline lock
  check, offline wheel build, and isolated wheel public-import smoke.
- JUnit: 333 collected, 332 passed, zero failed/errors, and one expected
  symlink-privilege skip. Exact argv, executable, cwd, environment, timeout,
  duration, stdout/stderr, exit, and pending-process checkpoints are recorded
  in `logs/m5/20260920T205607050597Z/commands.json`.

### Acceptance evidence

- Final evidence directory: `logs/m5/20260920T205607050597Z`.
- `acceptance_passed`: true; `pending_processes`: empty.
- Deterministic contract exports are byte identical. Contract SHA-256:
  `4b6c07486cdb34ca9f3280c0cc835f76978c390bbb01319d70690a2976bfda39`.
- Action-schema SHA-256:
  `a024c53c8e6393e8619f6cb4e0d8cba0668824c0cb345c7bd5cbfe65fc6651fd`.
- Built wheel: `localforge-0.1.0.dev0-py3-none-any.whl`; SHA-256:
  `7c31d73fbb6aa8eae8e5ff6e99a14a6eaf83c91d083f16cdb583ad2c22898b8b`.
  The isolated smoke imported the M5 model and agent APIs from this wheel and
  parsed a strict completion action.
- Post-run hash audit recomputed every recorded artifact with zero mismatch.
  `summary.json` SHA-256:
  `a81a4e79f68b853744e4da96031c856944fc5a8c93105cacc66f6830ce6e696d`;
  `commands.json`:
  `3e5a13e68942373435f3fd3f669c077e0cd07fdcc3df116ee656a68298bc8045`;
  `tests.xml`:
  `d4a92997849366211b9c8c4803706c996698365c3233ce5cc208336fa8547ffd`.
- Post-run process audit: no live `python`, `uv`, or `git` process.

### Deviations, known issues, and handoff

- Architecture deviations: none. The two-stage tool validation is the approved
  boundary: the model action selects a named tool with JSON arguments, then the
  M4 registry validates that tool's closed argument schema before execution.
- Dependencies added in M5: none. Real model, cloud, and Astra calls: none.
  Tests injected scripted providers and transports; no network request ran.
- Remaining M5 issues: none. llama.cpp grammar/template compatibility and real
  model quality remain the explicit M8 qualification risk.
- Existing later-stage environment blocks remain: .NET SDK 8+ and Windows
  Sandbox feature/CLI for M6, plus CUDA/CMake/model qualification for M8.
- Repository state: implementation remains untracked, with no implementation
  commit or persistent test worktree.
- Next approved milestone: M6 — Windows Sandbox backend and verification engine.
- Exact next action: reread M6 and inspect the final M0 prerequisite evidence,
  M3 Git-free snapshot exchange, M4 trusted check dispatch contract, and M1
  verification result schema. Implement the nonce/source/policy-bound Sandbox
  request/result protocol and fake backend security tests first. Do not execute
  generated code on the host, add a host fallback, install a model, call Astra,
  or begin M7.

- Live tamper case `runtime` was rejected and its Sandbox stopped (see `logs/m6-live-tamper.ndjson`).

- Live tamper case `request_hash` was rejected and its Sandbox stopped (see `logs/m6-live-tamper.ndjson`).

- Live tamper case `policy_hash` was rejected and its Sandbox stopped (see `logs/m6-live-tamper.ndjson`).

- Live tamper case `nonce` was rejected and its Sandbox stopped (see `logs/m6-live-tamper.ndjson`).

- Live tamper case `command_descriptor` was rejected and its Sandbox stopped (see `logs/m6-live-tamper.ndjson`).

- Live tamper case `runner_binary` was rejected and its Sandbox stopped (see `logs/m6-live-tamper.ndjson`).

- Live tamper case `result_hash` was rejected and its Sandbox stopped (see `logs/m6-live-tamper.ndjson`).

- Live tamper case `source` was rejected and its Sandbox stopped (see `logs/m6-live-tamper.ndjson`).

- Live tamper case `runtime` was rejected and its Sandbox stopped (see `logs/m6-live-tamper.ndjson`).

- Live tamper case `runner_binary` was rejected and its Sandbox stopped (see `logs/m6-live-tamper.ndjson`).

## 2026-09-23 — M7 completion gate

- Reread approved M7 objective, dependencies, steps, validation, acceptance,
  risks, and exclusions. Inspected M1–M6 domain, SQLite, Git, context/tool,
  provider, and Sandbox contracts before implementing.
- Added `src/localforge/conductor/reducer.py` (plan compiler and completion
  fence), `src/localforge/scheduler/scheduler.py` (derived readiness, scope
  lanes, preprepared tickets, atomic claims),
  `src/localforge/conductor/operations.py` (attempt transitions, bounded local
  retry, stale completion suppression), and
  `src/localforge/conductor/service.py` (single reducer queue, local worker and
  reviewer, Sandbox verification, candidate/integration, pause/cancel, report).
  Added `src/localforge/scheduler/__init__.py` and focused `tests/m7/*`.
- Acceptance fixture: `ScriptedInferenceProvider` read a file, listed the
  directory, created `src/hello.py` and `tests/test_hello.py`, requested the
  trusted `pytest` check, and completed. The fake Sandbox mailbox passed
  through the real M6 verifier; M3 created and integrated a real Git candidate;
  the conductor returned commit, check, attempt, and integration IDs. Failure,
  environment-error, and mid-worker pause variants also passed.
- Validation in `D:\003-Work\007-Agentic_Handler`:
  - `& .\.venv\Scripts\python.exe -m pytest tests\m7 -q --tb=short`:
    exit 0, 12 passed in 6.46s; `logs/m7-focused.log`.
  - `& .\.venv\Scripts\python.exe -m pytest -q --tb=short`:
    exit 0, 363 passed, 1 skipped in 93.72s; `logs/m7-full-regression.log`.
  - `& .\build\m6-runtime\ruff\ruff.exe check` on four M7 modules and
    `tests/m7`: exit 0; `logs/m7-lint.log`.
  - `& .\.venv\Scripts\python.exe -m compileall -q` on conductor/scheduler:
    exit 0; no output.
- One preexisting Windows physical-symlink fixture skipped (`WinError 1314`);
  junction, hardlink, ADS, and Git symlink rejection remain covered by M3.
- Architecture deviations: none. No new framework/dependency, real model,
  networked provider, or Astra call. Generated Python was staged for the fake
  Sandbox only and never executed on the host by the M7 fixture.
- M7 known limits: real llama.cpp/model quality and GPU capacity are M8;
  durable operator CLI/restart reconciliation and human report rendering are
  M10. The M7 `ConductorReport` is a typed return value, not yet a CLI report.
- Final process audit: `Get-Process python,pytest,wsb,WindowsSandbox` returned
  no processes; `wsb list --raw` returned an empty Sandbox inventory. No
  pending test, build, worker, or Sandbox process.
- Log SHA-256: focused `66431CB3BF3B7F2AEA5EE530BDDB29C211370F975264459ADCD3593FC55E1434`;
  full `D75165E402A3BCDAAFDF656C37703CE4480B0619B8C1D9932954E678C543FDE7`;
  lint `A4443AFDCFB6D7363ADB285762515CCF7CF50473B1A05C20C1A50F6BED4D26B0`.
- Git status still shows the implementation tree as untracked (`?? src/`,
  `?? tests/`, `?? docs/`, `?? implementation.md`, `?? progress.md`, etc.);
  no implementation commit or persistent extra worktree was created.
- Next approved milestone: M8 — real llama.cpp and hardware qualification.
  Exact first action is recorded near the top of this file; M8 was not started.

## 2026-09-23 — M8 start and prerequisite audit

- Reread approved M8 objective, dependencies M0/M5/M7, steps, validation,
  acceptance, risks, explicit exclusions, local inference architecture, and
  hardware benchmark plan. Inspected existing M5 provider adapter and M7
  conductor interfaces. No M8 implementation change yet.
- Approved pins: llama.cpp `b10948` / commit
  `5f436dddb440a288ee5611d7d1eca564a6aca9f4`, CUDA 12.8 Update 1,
  `GGML_CUDA=ON`, `CMAKE_CUDA_ARCHITECTURES=120`; Qwen2.5-Coder-7B-Instruct
  Q4_K_M at revision `13fb94bfda8c8cf22497dc57b78f391a9acb426a`, SHA-256
  `509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c`.
- Current `nvidia-smi`: RTX 5060, 8151 MiB total, 6160 MiB free, driver
  581.42. D: has approximately 1.17 TB free. `nvcc` and standalone `cmake`
  are not on PATH; Visual Studio 2026 includes CMake but only MSVC 14.16,
  14.29, 14.44, and 14.50 toolsets. NVIDIA's CUDA 12.8 Windows guide lists
  Visual Studio 2022 MSVC 193x (or Visual Studio 2019 MSVC 192x), so the current
  toolsets must be qualified or a supported toolset installed.
- External primary-source check: the pinned Hugging Face file page confirms
  4.68 GB and the approved SHA-256; NVIDIA's CUDA 12.8.1 guide confirms the
  compiler support table. No architecture deviation proposed.
- Pending processes: none at this checkpoint. Next action: provision the
  supported compiler/CUDA toolchain and verify exact versions before a build.

## 2026-09-23 — M8 pinned artifacts checkpoint

- Verified `b10948` resolves to the approved full llama.cpp commit and cloned
  it into ignored `build/m8-llama-source` at detached
  `5f436dddb440a288ee5611d7d1eca564a6aca9f4`.
- Verified the pinned server source implements `--kv-unified-per-slot`,
  `--kv-unified`, `--fit off`, `--flash-attn`, loopback host/API key, and the
  OpenAI-compatible `json_schema` response format required by M5.
- Located CMake 4.1.2 and Ninja under the existing Visual Studio 2026 tree.
  MSVC 14.29.30133 reports compiler 19.29.30159, which is CUDA 12.8's
  documented 192x-supported family. Qualifying this installed toolset avoids
  a second Visual Studio installation; the actual CUDA build remains the gate.
- Started the pinned 4,683,073,536-byte Qwen GGUF download into ignored
  `build/m8-model` (exec session 43994; `logs/m8-model-download.log`). Started
  NVIDIA CUDA 12.8.1 `cuda_nvcc` package download into ignored
  `build/m8-cuda-downloads` (exec session 28986;
  `logs/m8-cuda-nvcc-download.log`). The exact NVIDIA redistributable manifest
  and release manifest are saved in `build/` for SHA-256 verification.
- Pending processes: the two downloads above. Exact next action: verify
  downloads and assemble the minimal SHA-pinned, workspace-local CUDA toolkit;
  then compile pinned llama.cpp. No build or model execution has occurred.

## 2026-09-23 — M8 artifact integrity and toolchain checkpoint

- The Qwen download completed (session 43994, exit 0). `Get-FileHash -Algorithm SHA256`
  returned `509287F78CB4D4CF6B3843734733B914B2C158E43E22A7F4BF5E963800894D3C`;
  file length is exactly 4,683,073,536 bytes. The file remains in ignored
  `build/m8-model/qwen2.5-coder-7b-instruct-q4_k_m.gguf`.
- `scripts/setup_m8_cuda.py` assembled SHA-verified NVIDIA 12.8.1 CCCL,
  cudart, nvcc, and cuBLAS redistributables in ignored `build/m8-cuda-toolkit`;
  `logs/m8-cuda-setup.log` records the successful command. `nvcc --version`
  reports 12.8.93; `lib/x64/cuda.lib` is present for llama.cpp's driver link.
- Pending processes: no downloads or builds. Exact next action: compile the
  pinned llama.cpp server and benchmark with CUDA architecture 120 using the
  installed MSVC 19.29, then run the GPU smoke and live model checks.

## 2026-09-23 — M8 CUDA build in progress

- Added `scripts/build_m8_llama.py` to verify the source commit, activate the
  existing VS 2026 MSVC 19.29 developer environment, configure CMake/Ninja
  with CUDA 12.8.93 and architecture 120, and build `llama-server` and
  `llama-bench`. CMake configured successfully and identified NVIDIA CUDA
  12.8.93 with MSVC 19.29.30159; the 356-step build is active. The command is
  `.venv\Scripts\python.exe scripts\build_m8_llama.py`, exec session 93262,
  output `logs/m8-llama-build.log`.
- Added `scripts/hardware_benchmark.py` for pinned artifact/GPU inventory,
  structured schema and tool-envelope smoke, one/two-slot server qualification,
  and five-repeat llama-bench runs at 512/2048 prompt and 128 generation.
  Ruff passes both new scripts; runtime qualification waits for the build.
- Pending process: build exec session 93262. Exact next action: poll this
  session, resolve any compilation failure, then run inventory and one-slot
  structured smoke before implementing/running the 30-task end-to-end suite.

## 2026-09-23 — M8 live model and schema checkpoint

- CUDA build session 93262 exited 0. The pinned source built `llama-server.exe`
  and `llama-bench.exe`; CMake reports CUDA 12.8.93 and MSVC 19.29.30159.
  Reconfigured and rebuilt with `LLAMA_BUILD_UI=OFF` and
  `LLAMA_USE_PREBUILT_UI=OFF` after observing that the upstream default had
  fetched an optional UI bundle. The final build does not require that bundle.
- `scripts/hardware_benchmark.py inventory` passed. The GPU smoke listed
  `CUDA0: NVIDIA GeForce RTX 5060`; inventory is `logs/m8-inventory.json`.
- The first structured smoke exposed an M5 schema-generation implementation
  error: Pydantic made the worker `action` discriminator optional because its
  field had a default; llama.cpp omitted it and LocalForge rejected the
  response. Made `ToolAction.action` and `CompletionAction.action` required.
  The focused M5/M8 tests pass (36 passed), including a schema regression test.
  This preserves the approved schema-constrained provider-neutral design;
  architecture deviations: none.
- Live one-slot and two-slot structured smokes now pass; both reported 4096
  context per slot and generated valid complete/tool envelopes. One-slot
  post-load VRAM free: 1635 MiB; two-slot: 1411 MiB. Results are in
  `logs/m8-smoke.json` and `logs/m8-smoke-two-slot.json`. The two-slot profile
  remains unpromoted; 30-task success/throughput gates still apply.
- Started `scripts/hardware_benchmark.py bench` for 512/2048 prompt,
  128 generation, 5 repetitions; pending exec session 33246. Exact next
  action: finish benchmark, implement and run the real Qwen/M7 vertical slice
  with Windows Sandbox, then the 30-task qualification suite.

## 2026-09-23 — M8 first end-to-end trials and repair

- `scripts/hardware_benchmark.py bench` session 33246 exited 0; raw five-repeat
  measurements are saved in `logs/m8-bench.json` and per-prompt stdout/stderr
  files. The real model is served only on loopback with a generated API key.
- Added `scripts/m8_e2e.py`: independent Git/SQLite projects, the real M7
  conductor and Qwen provider, live M6 Windows Sandbox verification, and
  per-attempt model/tool exchange logs. Trial 1 prematurely claimed completion;
  the Sandbox check failed as expected (85.82 s). The worker now requires
  successful `apply_patch` and `run_check` tool actions before its completion
  branch is included in the response grammar. This is a deterministic
  implementation guard within the approved architecture.
- Trials 2 and 3 revealed a missing data path: `apply_patch` requires the
  exact current source hash, but the visible `read_file` tool result omitted
  that conductor-owned hash. Qwen invented one; the broker correctly returned
  `stale_source`. The next turn eventually reached llama.cpp HTTP 400 from
  the 4096-token context. `append_tool_exchange` now includes the exact
  current source hash in every trusted tool-result message. M5/M7/M8 focused
  regression passes (48 tests). No cloud/Astra call.
- Trial 4 is running with the hash repair: exec session 96306, model/tool log
  `logs/m8-task-004-model.jsonl`. Pending process: this trial. Exact next
  action: inspect trial 4 outcome, then resolve any remaining local protocol,
  test, or context failure before starting the 30-task qualification run.

## 2026-09-23 — M8 real vertical slice passed; 30-task run started

- Trial 4 successfully read, patched, and requested the trusted pytest check,
  then failed safely because its generated test imported the wrong module and
  its completion omitted changed-path/check declarations. The worker response
  grammar now requires those declarations, and the fixture explicitly states
  `from src.hello import main`; focused M5/M7/M8 tests pass (48 tests).
- Trial 5 completed the real M7 vertical slice: Qwen created source and test,
  live Windows Sandbox passed pytest, M3 published a real Git candidate, and
  the report contained the integrated SHA. Trial 6 added an independently
  committed protected contract test outside model write scope with a distinct
  `hello-006` expected output; it also passed (99.345 s). Both used one slot
  and no Astra. Their model/tool exchanges and full state are under
  `logs/m8-task-00{5,6}-model.jsonl` and `build/m8-e2e-state/task-00{5,6}`.
- Added `docs/models.md` with exact artifact pins, reproducible preparation
  commands, the one-slot default, unpromoted two-slot profile, and measured
  prompt/generation throughput. Updated `scripts/setup_m8_cuda.py` to fetch
  and verify the SHA-pinned NVIDIA redistributable manifest itself when absent.
- Started 30 distinct protected-output contract trials (indices 7–36) with
  `scripts/m8_e2e.py --start-index 7 --tasks 30 --continue-on-failure`.
  Pending exec session 19986; live outcomes append to `logs/m8-e2e.jsonl`.
  Each trial uses its own Git/SQLite state and real Windows Sandbox. Exact next
  action: monitor session 19986 through completion, record pass/fail and timing,
  then rerun cold one/two-slot streaming smoke and full regression before
  deciding whether M8's acceptance gate is satisfied. Two-slot remains off.

## 2026-09-24 — M8 qualification resumed after interruption

- Session 19986 was interrupted after trials 7, 8, and 9 had each passed.
  Trial 10 completed its model/tool sequence but produced no signed Sandbox
  result or outcome record, so it is excluded rather than inferred. No stale
  Python, llama-server, `wsb`, or Windows Sandbox process remained at resume.
- The managed execution sandbox initially prevented the llama-server key-file
  ACL (`icacls` exit 5). The already-authorized local qualification was rerun
  with the required Windows permissions; no implementation or architecture
  change was made.
- Started indices 11–37 to supply the remaining 27 counted trials, command
  `.venv\Scripts\python.exe scripts\m8_e2e.py --start-index 11 --tasks 27
  --continue-on-failure`, exec session 27319. Trials 11–13 passed live Qwen,
  protected Windows Sandbox pytest, candidate creation, and Git integration.
  Counted one-slot qualification is 6/30 passed, 0 failed; post-load free VRAM
  is 1156 MiB, above the 512 MiB gate.
- Pending process: exec session 27319. Exact next action: monitor it through
  trial 37, retain every outcome in `logs/m8-e2e.jsonl`, then run cold
  one/two-slot streaming smoke, full regression, lint, process audit, and close
  M8 only if the acceptance criteria pass. Two-slot remains unpromoted.

## 2026-09-24 — M8 qualification halfway checkpoint

- Counted trials 7–9 and 11–22 have all passed: 15/30 passed, 0 failed.
  Every trial used real Qwen inference, required successful read/patch/check
  tool sequencing, passed an immutable output contract in a fresh Windows
  Sandbox, produced a candidate commit, and published the integration SHA.
- The resumed one-slot server reports 1156 MiB free VRAM after load. No OOM,
  crash, malformed/truncated response, context failure, verification failure,
  or integration conflict has occurred in the counted set.
- Pending process remains exec session 27319, currently advancing through
  trials 23–37. Exact next action and M8 closure gates are unchanged.

## 2026-09-24 — M8 completion gate

- Milestone: M8. Status: `complete`; M0–M8 are complete. Reread and satisfied
  the approved M8 objective, dependencies, steps, validation, acceptance,
  risks, and exclusions. Architecture deviations: none. No Astra/cloud call.
- Files created: `scripts/setup_m8_cuda.py`, `scripts/build_m8_llama.py`,
  `scripts/hardware_benchmark.py`, `scripts/m8_e2e.py`, `docs/models.md`,
  `tests/m8/__init__.py`, and `tests/m8/test_llama_runtime.py`.
- Files modified: `src/localforge/models/llama.py`,
  `src/localforge/models/openai_compatible.py`,
  `src/localforge/models/protocol.py`, `src/localforge/agents/prompts.py`,
  `src/localforge/agents/worker.py`, `src/localforge/conductor/service.py`,
  `implementation.md`, and `progress.md`.
- Implemented exact model size/SHA verification; pinned source/CUDA build;
  loopback-only llama-server lifecycle with an ACL-restricted generated key;
  asserted effective slot/context limits and VRAM margin; one-slot default and
  explicit unpromoted two-slot profile; structured/tool-envelope and streaming
  smoke; reproducible benchmark collection; and real-Qwen M7 conductor tasks
  through protected Windows Sandbox checks and Git publication.
- Real inference exposed three implementation gaps that were repaired without
  changing architecture: required action/completion schema fields, a grammar
  gate preventing completion before successful `apply_patch` and `run_check`,
  and delivery of the conductor-owned current source hash in trusted tool
  results. Focused tests cover the schema gate; deterministic code enforces the
  tool sequence.
- Artifact/build commands passed: `scripts/setup_m8_cuda.py` (CUDA 12.8.93),
  `scripts/build_m8_llama.py` (MSVC 19.29.30159, CMake/Ninja, CUDA architecture
  120), `scripts/hardware_benchmark.py inventory`, `smoke`,
  `smoke --slots 2`, and `bench`. Pinned Qwen length is 4,683,073,536 bytes and
  SHA-256 is `509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c`.
- `llama-bench`, five repetitions: 512-token prompt 3218.10 ± 36.68 tokens/s;
  2048-token prompt 3153.40 ± 16.68; 128-token generation 71.96 ± 0.55 and
  72.55 ± 0.12 tokens/s respectively.
- Cold one-slot smoke: 4096 context, 1393 MiB post-load free VRAM, 0.040 s
  first token, 1.752 s total streaming latency, 1408 MiB minimum sampled free
  VRAM. Cold two-slot smoke: two 4096 contexts with unified KV, 1317 MiB
  post-load free, 0.041 s first token, 1.802 s total, 1274 MiB minimum sampled
  free. Both passed schema/tool envelopes; two slots remain unpromoted because
  no 10% throughput benefit was demonstrated.
- Formal one-slot qualification: counted trials 7–9 and 11–37, 30/30 passed,
  0 failed, 0 provider errors, 120 schema-valid model responses, 305,614 input
  tokens, 12,439 output tokens, 0 Astra calls. Total duration 2968.153 s;
  mean 98.938 s, range 92.224–119.035 s. Lowest recorded post-load free VRAM
  was 1156 MiB. Interrupted trial 10 was excluded because it had no signed
  Sandbox result. Summary: `logs/m8-qualification-summary.json`.
- Final validation: elevated workspace-local full regression exited 0,
  `367 passed, 1 skipped in 100.12s`, JUnit `logs/m8-pytest.xml`. The skip is
  the known Windows token inability to create a physical symlink; junction,
  hardlink, ADS, and Git symlink rejection remain covered. Focused M5/M7/M8
  regression after final protocol cleanup exited 0, `48 passed in 7.08s`.
  `compileall -q src scripts` exited 0. Scoped Ruff over every M8-created or
  modified code/test file exited 0. A repository-wide Ruff audit still reports
  278 historical style findings outside the M8 gate; no bulk unrelated rewrite
  was made. Two unelevated pytest attempts were invalid because the managed
  runner denied its temp-root ACL; the elevated run above is the valid result.
- Evidence SHA-256: qualification summary
  `22BC56B2BC04B2AD9483C214A54B913493C3F5DF2C81477E015EF6C4BA1A526B`;
  benchmark `FFEF83C7A670FE832EEE32C7A2B34B8CC04FDC14B5129B2F657886B9DC37DB0F`;
  one-slot smoke `1879A873999261235AAEA8B74A46BC1B76140ED97127DCEED733D8E3B2901F2F`;
  two-slot smoke `2B41D6A20A41DC3231E5ECB8B1C79958F8CA0E69B4AEDA2B112D24E4DBE9B382`;
  JUnit `0FDBD5743032BD0E663C86636F5B2EBC7BDBD8ED7F856F9281B87ED6E64FBD3B`;
  llama build log `9F4A6AF8EF8E174F1C764851321EED4D2C77D76C7199CD56DE90969CE969A9D4`.
- Final process audit found no Python, llama-server, `wsb`, or Windows Sandbox
  process. Elevated `wsb list --raw` returned an empty environment inventory.
  Pending processes: none.
- Remaining known issues: two-slot is deliberately not qualified for promotion;
  the physical-symlink test skip and repository-wide historical Ruff backlog
  remain as recorded. Neither blocks the approved M8 acceptance criteria.
- Next approved milestone: M9 — Astra supervisor and budget governor. Exact
  next action: in a new milestone turn, reread M9 and inspect the M2/M5/M7/M8
  event, provider, conductor, and configuration boundaries. Use mocked API
  traffic; no live Astra call without the plan's separate authorization.

## 2026-09-24 — M9 start checkpoint

- Milestone: M9. Status: `in_progress`; M0–M8 remain complete. Reread the
  approved M9 objective, files, dependencies, steps, validation, acceptance,
  risks, and exclusions before editing implementation code.
- Inspected the existing supervisor domain contracts, event appender,
  configuration, provider protocol, conductor boundary, SQLite migrations,
  atomic budget reservation API, errors, and persistence tests. The existing
  schema already stores reservations, model calls, token usage, price snapshots,
  and UNKNOWN billing state; M9 can extend these contracts without redesign.
- Planned files: create `src/localforge/supervisor/{__init__,protocol,
  pricing,budget,packets,openai_responses}.py` and focused `tests/m9` coverage;
  modify persistence/configuration only where the approved M9 transaction and
  opt-in contracts require it.
- Architecture deviations: none. Pending processes: none. No cloud or Astra
  call has been made. Exact next action: inspect the complete persistence
  transition methods and configuration schema, verify official OpenAI pricing
  availability for the configured model, then implement and mock-test M9.

## 2026-09-24 — M9 local implementation and mocked acceptance

- Milestone: M9. Status: `validation_pending`; all code and local validation
  are complete. The only remaining planned gate is the separately authorized,
  billable live Astra smoke. Architecture deviations: none.
- Created `src/localforge/supervisor/__init__.py`, `protocol.py`, `pricing.py`,
  `budget.py`, `packets.py`, and `openai_responses.py`; created
  `tests/m9/{__init__,conftest,test_pricing_budget,test_packets,
  test_openai_responses}.py` and `scripts/m9_live_smoke.py`.
- Modified `src/localforge/config.py`, `errors.py`, and
  `persistence/store.py`. Added runtime price fields, typed supervisor errors,
  model-call lookup, and atomic compare-and-swap transitions that update model
  calls and reservations together from RESERVED to SETTLED, RELEASED, or
  UNKNOWN. Final billing states cannot be replayed or overwritten.
- Implemented a provider-neutral supervisor protocol, integer-microdollar
  pricing, worst-case reserve-before-send, actual usage settlement across
  ordinary/cached/cache-write/output tokens, project/daily/call caps,
  project opt-in, local-failure exhaustion policy, automatic-final-review
  prohibition, budget-blocked events, and refusal to resend UNKNOWN outcomes.
- Implemented deterministic packet redaction and truncation with content hashes,
  32-file/16-KiB-file/60-KiB-diff/24-KiB-failure limits and a conservative
  20,000-visible-input-token envelope. The Responses request uses `store=false`,
  a strict structured-output schema normalized to the documented supported
  subset, stable instructions, no tools, and no persistent conversation.
- Official OpenAI documentation checked on 2026-09-24 confirms the
  `gpt-6-astra` Responses/Structured Outputs surface and Standard prices per
  million tokens: $10 input, $1 cached input, $12.50 cache writes, $50 output.
  Each call stores the dated source URL and exact integer rate snapshot.
- Focused mocked acceptance command (elevated for the known pytest temp ACL):
  `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp
  build\m9-pytest-final tests/m9` exited 0: `10 passed in 0.16s`.
- Final scoped lint over all M9 source/tests/script and modified shared files
  exited 0: `All checks passed!`. `compileall -q src tests/m9
  scripts/m9_live_smoke.py` exited 0. The no-credential smoke preflight exited
  safely with `OPENAI_API_KEY is required`; it made no network/API call.
- Final elevated full regression exited 0: `377 passed, 1 skipped in 91.51s`.
  JUnit: `logs/m9-pytest-final.xml`, SHA-256
  `E2DAEF0F2D8B822FE7B56F61D6F04E53D0562EC11A4094CE9EF206AEEBBF6E34`.
  The sole skip remains the known host-token symlink privilege limitation;
  junction, hardlink, ADS, and Git symlink rejection coverage still passes.
- `git diff --check` passed. The implementation tree remains untracked, as in
  prior milestones; no implementation commit exists. `wsb list --raw` reports
  zero Sandbox environments. The Store Sandbox server process is idle platform
  infrastructure, not a pending environment. Pending LocalForge processes: none.
- No API credential exists in process, user, or machine environment and no live
  Astra call was made. Exact next action: obtain explicit authorization and
  credential availability, run the prepared one-call smoke, record response ID,
  usage, cost state and evidence hash, then close M9 or repair only a concrete
  provider-contract failure. M10 must wait.

## 2026-09-24 — M9 live-smoke authorization checkpoint

- The user authorized the prepared single live `gpt-6-astra` smoke by replying
  `continue`. This authorizes one call under the existing hard $0.40 worst-case
  reservation and configured project/daily caps.
- A value-presence-only check found `OPENAI_API_KEY` absent from the process,
  user, and machine environments. No secret value was read or printed, no
  request was sent, and the one-call authorization remains unused.
- Pending processes: none. Exact next action: make `OPENAI_API_KEY` available to
  the Codex host, then run `.venv\Scripts\python.exe
  scripts\m9_live_smoke.py` once. Inspect `logs/m9-live-smoke.json` and the
  durable ledger before marking M9 complete. M10 remains gated.

## 2026-09-24 — M9 subscription transport architecture deviation

- Milestone: M9. Status: `in_progress`. The user clarified that the exceptional
  supervisor must use their ChatGPT Plus/Codex subscription rather than a
  separately billed API key. The earlier one-call authorization remains unused.
- Existing decision: the approved plan fixed Astra to the OpenAI Responses API
  with API-key billing and dollar reservations.
- Problem discovered: API-key Responses traffic does not consume the user's
  ChatGPT Plus/Codex allowance, so the implemented default cannot meet the
  clarified product requirement.
- Evidence: official Codex authentication and non-interactive-mode documentation
  states that `codex exec` reuses saved ChatGPT authentication and supports
  ephemeral runs, JSONL events, output schemas, and usage reporting. Host checks
  found Codex CLI `0.155.0-alpha.16` installed and `codex login status` reported
  `Logged in using ChatGPT`.
- Proposed change: retain the provider-neutral contract, packets, escalation
  policy, hard call/token caps, durable reservation states, and optional
  Responses adapter; add a locked-down Codex CLI subscription adapter and make
  it the default. Subscription calls record zero metered API cost while tracking
  calls and tokens against LocalForge limits.
- Files/components affected: supervisor configuration, pricing snapshot,
  subscription transport, focused tests, live-smoke runner, and handoff docs.
- Migration/rework cost: small to moderate and limited to M9 provider plumbing.
  Can implementation continue without this change: no.
- Pending processes: none. Exact next action: implement and mock-test the
  subscription adapter, run the full regression, then consume the already
  authorized single live smoke through the saved ChatGPT login.

### M9 subscription token-limit deviation (before implementation)

- Existing decision: provider-enforced output-token ceiling on every request.
- Problem discovered: supported Codex CLI configuration has no equivalent of
  Responses `max_output_tokens`; its internal prompt also adds input overhead.
- Evidence: installed `codex exec --help` and official configuration reference
  provide JSONL usage reporting but no output-token ceiling.
- Proposed change: reserve the full configured per-call input/output allowance;
  retain hard call, packet, timeout, and output-byte limits. Reconcile reported
  usage after completion. Preserve usage on an overrun, mark it UNKNOWN, and
  fence further subscription calls for that project pending human review.
  Token ceilings are post-run acceptance limits for subscription mode, not a
  promise that Codex cannot consume more tokens. API mode retains its existing
  provider-enforced output limit. No automatic API fallback is allowed.
- Files/components affected: subscription transport, usage settlement,
  reservation fence, tests, and handoff docs. Rework cost: small, M9-only.
- Can implementation continue without this change: no for supported Plus CLI
  use. This implements the user's explicit subscription requirement.

## 2026-09-24 — M9 Plus transport implementation and isolation hold

- Milestone: M9. Status: `in_progress`, fail-closed. M0–M8 remain complete.
  The user clarified that their ChatGPT Plus/Codex allowance, rather than
  separate API billing, must fund exceptional supervision. No live model call
  has been made, so the previously authorized one-call smoke remains unused.
- Files created: `src/localforge/supervisor/codex_subscription.py`,
  `src/localforge/supervisor/_codex_process.py`,
  `tests/m9/test_codex_subscription.py`, `tests/m9/test_codex_process.py`,
  and `scripts/m9_codex_probe.py`. Files modified:
  `src/localforge/config.py`, `supervisor/{__init__,protocol,pricing,budget,
  openai_responses}.py`, `persistence/store.py`, `scripts/m9_live_smoke.py`,
  `tests/m9/test_openai_responses.py`, `implementation.md`, and `progress.md`.
- Behavior: subscription is the default provider; Responses API is an explicit
  optional provider. Subscription preflight verifies pinned CLI version and
  ChatGPT login, rejects inherited API credentials, and currently refuses to
  send any packet because tool isolation has not been qualified. Mocked calls
  retain strict packet/source validation, per-project opt-in, escalation/call
  caps, token usage, zero metered API cost, durable UNKNOWN states, and a
  project fence after an overrun. The CLI subprocess uses an argv-only hidden
  launch, bounded capture, deadline, and owned process-tree cleanup.
- Offline tool inventory command: `.venv\Scripts\python.exe
  scripts\m9_codex_probe.py` against a loopback-only fake Responses server,
  exit 0, one local request, zero actual model requests. The pinned CLI still
  advertised `functions.exec` and `collaboration` tools through
  `additional_tools` despite candidate disable flags. Evidence:
  `logs/m9-codex-offline-probe.json`, SHA-256
  `128564B3E0031D07E265711E6482878ECC0C8A6DFF8FB67AB57CF38DC207C57A`.
  The evidence retains tool names and message lengths, not full tool schemas.
  This is a concrete security blocker under the approved rule that Astra
  cannot run host commands or mutate state. Prompt-only restrictions are
  insufficient. The transport's `TOOL_ISOLATION_QUALIFIED=False` gate prevents
  all live subscription calls until the boundary is demonstrated.
- Validation: `pytest -q -p no:cacheprovider tests/m9/test_codex_process.py`
  passed 6 local subprocess tests; mocked subscription tests reached 35 passed
  and one duplicate-turn parser failure, which was fixed. Post-fix
  `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
  tests\m9\test_codex_subscription.py -k jsonl --junitxml
  logs\m9-subscription-parser.xml` exited 0: 25 passed, 11 deselected.
  JUnit SHA-256:
  `28D02BBCBDDD3567DBA708BA97A388D41BDD66809598F512ADD73BBA56178312`.
  After adding a direct send guard, the no-temp parser/guard selection exited
  0: 26 passed, 11 deselected, JUnit `logs/m9-subscription-pure.xml`, SHA-256
  `E6B30888795AC050DFB9F2160E7DD753F9D326D6A216307AF618D7101D31D8A3`.
  `compileall -q src tests/m9 scripts/m9_live_smoke.py
  scripts/m9_codex_probe.py`, scoped Ruff, and `git diff --check` exited 0.
  Since the implementation is untracked, `git diff --check` does not inspect
  its whitespace; Ruff and compileall are the valid source checks.
  Safe smoke preflight exited 1 with the intended isolation-gate message;
  `logs/m9-live-smoke.json` does not exist.
- A non-elevated focused M9 pytest attempt exited 1 because the managed Windows
  token cannot enumerate pytest's temp root (`WinError 5`); 29 tests without
  temp fixtures passed, 23 fixture setups errored. It is not a code failure.
  An elevated offline tool-denial probe was requested but automatic approval
  review rejected execution because its reviewer hit a usage limit and said to
  retry after reset or ask the user. This was a review availability failure,
  not a finding that the local probe was unsafe. The read-only account limits
  tool independently reported Plus plan and remaining core usage, so the
  approval reviewer limit is separate from the user's current Codex window.
- Deviations: subscription transport and post-run token-limit semantics as
  recorded above. The original M9 Responses provider remains available only
  by explicit configuration. The approved no-tool supervisor boundary has not
  changed. Remaining known issues: tool isolation unproven, full focused and
  repository regression not yet rerun under the required Windows permissions,
  and one authorized live smoke still pending. No M10 work has started.
- Pending LocalForge processes: none. Exact next action: when automatic approval
  review is available, run localhost-only `scripts/m9_codex_probe.py
  --tool-probe exec` and `--tool-probe spawn` with approved permissions. Inspect
  their tool-result evidence and identify a documented deterministic no-tool
  configuration. Only then remove the fail-closed gate, run full M9/full repo
  regression, execute the one authorized subscription smoke, and close M9 if
  all acceptance conditions pass. M10 remains gated.

## 2026-09-24 — M9 tool-route probes and full regression

- Milestone: M9. Status: `in_progress`, live supervisor fail-closed. M0–M8
  remain complete; M10 has not started. The prior automatic approval reviewer
  limit cleared, allowing local-only probes and elevated Windows pytest.
- Offline diagnostic changes: added `scripts/m9_deny_codex_tool.py`; extended
  `scripts/m9_codex_probe.py` with synthetic tool-call, standalone, and hook
  modes. No model/API/Plus inference call was made. These probes use an empty
  Codex home, a loopback fake Responses server, and a fixed harmless packet.
- `scripts/m9_codex_probe.py --tool-probe exec` exited 0 as a probe runner,
  captured two loopback requests, and did not create the sentinel file. The
  CLI logged `code-mode host is disabled`; its synthetic `functions.exec` call
  failed closed. Evidence `logs/m9-codex-offline-probe-exec.json`, SHA-256
  `22C67C7644F2B0399AF58C41E2208675882D6ADD19A45794B497FF9FB85EF8D6`.
- `scripts/m9_codex_probe.py --tool-probe spawn` also exited 0 as a probe
  runner and made two loopback requests. The synthetic
  `collaboration.spawn_agent` call reached the tool router, then failed with
  `no thread with id` because the test thread was ephemeral. Evidence
  `logs/m9-codex-offline-probe-spawn.json`, SHA-256
  `D0DFEB01C1CD95458480C650E3D0C836A18493BFF2CCC4DCDC5503F2F5F89A4A`.
  `--no-daemon` did not remove those advertised tools. A fixed deny-all
  PreToolUse hook, including a controlled hook-trust probe in the isolated
  home, did not intercept the collaboration route. Its last evidence is
  `logs/m9-codex-offline-probe-spawn-standalone-hook-trusted.json`, SHA-256
  `C2B03F7D72F816EAAE032C27AA7373C10A26C2553242A0418B0CED8EAD5F6FC3`.
  A further standalone inventory run with production's `--output-schema` and
  `--output-last-message` flags still advertised the same tools. Evidence:
  `logs/m9-codex-offline-probe-standalone.json`, SHA-256
  `26B684C2A74D0FBE82908FA19A3E89AE143C9D14CF2E04609F0E250FB166D8AD`.
  Thus there is no verified no-tool subscription boundary; do not remove
  `TOOL_ISOLATION_QUALIFIED=False` or run the live smoke yet.
- The focused elevated M9 run first exited 1 with 42 passed/11 failed. All 11
  failures shared one local implementation defect: `BudgetGovernor` used wall
  time for call creation while the state store used its deterministic clock
  for settlement, making `updated_at < created_at`. Changed
  `src/localforge/supervisor/budget.py` to default to the store clock. The
  immediate rerun exited 0: `53 passed in 7.00s`; JUnit
  `logs/m9-pytest-subscribed-rerun.xml`, SHA-256
  `03D8671E06749F3FFD69F4BEEC82C89BA0759EA019712C24044186AC2A285F60`.
- Full elevated regression command:
  `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp
  build\m9-full-regression --junitxml logs\m9-full-regression.xml` exited 0:
  `420 passed, 1 skipped in 124.24s`. The only skip is the known physical
  symlink privilege limitation; other link/path rejection tests passed. JUnit
  SHA-256 `D9B38F65E3CEA9CD393013741B6CB7A149CF8F40858502BEDEAE4CDBD6915AAD`.
  Scoped Ruff over M9 source/tests/scripts and `compileall` exited 0.
- Architecture deviation status: the subscription transport and post-run
  token-limit semantics remain as recorded above. No change was made to the
  approved rule that the exceptional supervisor cannot operate tools. The
  available CLI route still fails that rule. Remaining known issue: no
  supported, proven no-tool ChatGPT subscription transport. The previously
  authorized single live smoke remains unused.
- Pending LocalForge processes: none. Exact next action: investigate a
  supported Codex/App Server/SDK no-tool setting or equivalent enforced
  boundary, prove it against the loopback tool-call probes, and only then
  remove the fail-closed gate and run the one live smoke. Keep M10 gated.

## 2026-09-24 — M9 app-server protocol audit

- Milestone: M9. Status: `in_progress`, blocked at the live no-tool gate.
  Reread M9 acceptance and the supervisor security invariant. No code or
  architecture change was made; no ChatGPT/API inference call was made.
- Read-only command `codex app-server generate-json-schema --experimental
  --out build\m9-appserver-schema` exited 0. Inspected the generated
  `v2\ThreadStartParams.json` and `v2\TurnStartParams.json` field lists.
  Neither request has a tool-choice, tool-deny, or built-in-tool-disable field.
  `thread/start.dynamicTools` accepts an optional array of additional client
  tool specs; `sandbox`/`sandboxPolicy` and `permissions` constrain execution
  but do not remove the built-in collaboration router. This schema therefore
  provides no qualified no-tool transport. The two inspected schema files have
  SHA-256 values `80A40A7FAC15B4BF70EFB7F893FB353ACC0A0D30C68F54AEE4F01923DECA85DE`
  and `07771223642E1B61BD9AAC0069FC0F98143A1C047724CA02C7CEB13653442738`.
- Prior validation remains current because no source changed: focused M9
  `53 passed`; full regression `420 passed, 1 skipped`; scoped Ruff and
  compileall passed. No new tests were required for this read-only audit.
  `logs/m9-live-smoke.json` remains absent. The single authorized live call
  remains unused. The `TOOL_ISOLATION_QUALIFIED=False` guard stays in place.
- Process audit: this turn launched no persistent LocalForge process. A
  filtered `Get-CimInstance Win32_Process` audit was denied by the host;
  `Get-Process` showed only the Codex desktop process among matching names.
  No probe, test, or smoke command is pending.
- Remaining issue: no documented and experimentally qualified no-tool
  ChatGPT-subscription surface. Exact next action: when a supported Codex
  release or official surface exposes deterministic tool exclusion, qualify
  it with the existing localhost fake-response probes, including an attempted
  `collaboration.spawn_agent` call. Only after the tool route is denied before
  execution may the code gate be removed, focused/full checks rerun if code
  changes, and the one authorized live smoke executed and settled. Do not
  repeat the completed CLI flags, hook, or app-server schema audits without a
  changed capability. M10 remains gated.

## 2026-09-25 — M9 isolation repair in progress

- Reopened the blocker with a concrete new lead: Astra's model catalog sets
  `tool_mode=code_mode_only` and `multi_agent_version=v2`, overriding the
  intended feature-only restrictions. The prior conclusion that a future
  Codex release was required was premature. A documented `model_catalog_json`
  override can pin direct tool routing and clear collaboration metadata.
- Offline candidate probes now reject `collaboration.spawn_agent` with
  `unsupported call: collaborationspawn_agent`. The sole remaining advertised
  tool, `functions.request_user_input`, rejects a valid request with
  `request_user_input is unavailable in Default mode`. No host action, cloud
  call, or subscription usage occurred. Candidate evidence:
  `logs/m9-codex-offline-probe-spawn-standalone-direct-catalog.json`,
  `logs/m9-codex-offline-probe-input-standalone-direct-catalog.json`, and
  `logs/m9-codex-offline-probe-spawn-standalone-stable-direct.json`.
- Downloaded the official standalone Codex 0.156.1 Windows npm artifact into
  `.tools/codex-0.156.1`; registry metadata and the SHA-512 integrity-verified
  archive are retained there. Both the existing desktop executable and this
  standalone executable pass the candidate spawn rejection. No global install
  or account configuration changed.
- Implementing a hash-pinned catalog and executable profile, shared between
  production and offline probes, plus supervisor-only base instructions and
  fixed CLI-overhead accounting. `TOOL_ISOLATION_QUALIFIED` remains false until
  the exact final profile passes shell, patch, code-mode, collaboration and
  input-tool tests. The invariant prohibiting supervisor host actions remains
  unchanged; this is an implementation fix, not an architecture deviation.
- Exact next action: complete/profile-test the transport, run hostile fake
  responses against both pinned executables, run focused/full regression, then
  use the still-unused single authorized live smoke only if qualification
  passes. M10 remains gated. No background LocalForge process is pending;
  one delegated local test-authoring audit is active in this session.

## 2026-10-01 — M9 restricted Plus profile validated, live smoke pending

- Resumed from the M9 isolation checkpoint. The desktop Codex binary had
  updated to `codex-cli 0.159.0`; its SHA-256 is
  `86E8EF1013F98DF51FDEEA446597F7E3CA32E454D1D4D8C0402A68B03C311D70`.
  Added it to the exact-hash allowlist after requalification. The previous
  pinned standalone 0.156.1 profile also passed five hostile-tool probes.
- The final shared profile uses the bundled hash-pinned Astra catalog
  (`C61FD11E375D6081A4A69C525E1E58DEE58C0807DF762C130CAB4D0D28360C55`),
  direct mode, no collaboration metadata, disabled shell/code/browser/app
  features, ephemeral read-only Codex, ChatGPT-only authentication, and
  supervisor-only instructions. Each fake-response test captured
  `gpt-6-astra`, no top-level tools, and only inert `request_user_input` in
  additional tools. Forced `exec`, shell, patch, and agent-spawn calls returned
  unsupported errors before host execution; a valid input request returned
  unavailable in Default mode. No sentinel was created. The five desktop
  probe evidence files are
  `logs/m9-codex-offline-probe-{exec,spawn,shell,patch,input}-qualified-desktop-0159.json`.
  SHA-256 in that order: `CC16419D355626D59E9223A77A501F86B560C390AB9CDF26E0D4E185146D9C6C`,
  `3E8E148FE2C62519074EF10C444D563A044A795DD8DD7B74240DD3260FDB4D5A`,
  `298D9D0FCB47222B57A89111CA7EB9FAD1E210F0C4636524BD1A007AA4EFC70C`,
  `7CE20C8EB27D2028BA603B758E5EF8E6BFE241B649DFFFDED708CE39C49D6743`,
  `E00CE02B7D674D9F83254E1C2FBEF3866988A5DC9C525EC6840A2E770CA43CF8`.
- Files changed for this repair: `src/localforge/supervisor/codex_subscription.py`,
  new `src/localforge/supervisor/codex_astra_catalog.json`,
  `scripts/m9_codex_probe.py`, `tests/m9/test_codex_subscription.py`, new
  `tests/m9/test_codex_isolation_profile.py`, and `pyproject.toml` package data.
  `TOOL_ISOLATION_QUALIFIED=True` now follows the successful exact-profile
  qualification. No architecture deviation: the supervisor still cannot
  execute host tools. The remaining advertised input tool is inert in the
  noninteractive default mode and has no host-action capability.
- Focused command `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
  tests\m9 --basetemp build\m9-focused-test --junitxml
  logs\m9-focused-isolation.xml` exited 0: 65 passed in 7.06s. JUnit SHA-256
  `2EF5BB455578AF4B00AD5296FC7508AC7AA62E0E5436C8B422845DD0C7FAC955`.
  Full command `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
  --basetemp build\m9-full-2026-10-01 --junitxml
  logs\m9-full-2026-10-01.xml` exited 0: 432 passed, one known host-token
  symlink privilege skip in 124.88s. JUnit SHA-256
  `44C28A97D1CDC186540264AEFD1FB3F1F13EBD8FEC565C5C65ECB137514D949B`.
  Scoped Ruff and compileall passed. `uv build --wheel --offline` first failed
  because the new workspace cache lacked setuptools; `UV_CACHE_DIR=build\uv-cache
  uv build --wheel` then exited 0. The wheel includes the catalog and has
  SHA-256 `A696EA188CE9E6428887FF9F5769A8082BD49C49EF7C2D11D9B624C49CA66463`.
- `codex login status` reported ChatGPT login and the real subscription
  transport preflight passed with the currently pinned desktop executable.
  The live smoke marker is still absent; no model call has been made. No
  persistent LocalForge command is pending. Exact next action: run the one
  previously authorized `scripts/m9_live_smoke.py` call, inspect its output,
  billing state and usage, and close M9 only if the live acceptance passes.
  M10 remains gated.

## 2026-10-01 — M9 live gate passed and milestone complete

- The one previously authorized command `.venv\Scripts\python.exe
  scripts\m9_live_smoke.py` exited 0. Its unique run ID is
  `491a4f44-60a1-461b-8403-9d3efe026746`; the durable state directory is
  `build/m9-live-state/491a4f44-60a1-461b-8403-9d3efe026746`. The evidence
  marker `logs/m9-live-smoke.json` records `status=passed`, provider
  `codex_subscription`, response ID
  `01a0f430-2ad5-7bd1-8c25-8c7bf0800906`, valid `require_human` decision,
  2,593 input and 193 output tokens, and `billing_state=settled`.
  Evidence SHA-256 is
  `8DBE4D861F2FCB56B9B9F8D88D167B0163010F4B95B3EBFF93A83B5CFFF8316A`.
  An independent read-only SQLite query found exactly one `model_calls` row,
  matching request key `m9-live-491a4f44-60a1-461b-8403-9d3efe026746`,
  with `(billing_state, provider)=('settled','chatgpt')`. No retry occurred.
- M9 acceptance is complete: mocked tests cover routine-event suppression,
  bounded packets, caps, UNKNOWN fences and token settlement; five hostile
  localhost probes per qualified CLI binary verify host-tool rejection; one
  live ChatGPT-subscription decision parsed and settled; focused and full
  regression, Ruff, compileall, and wheel packaging passed. The only full
  suite skip is the existing Windows symlink privilege limitation. No further
  architecture deviation was needed beyond the previously recorded
  subscription transport and post-run token-limit semantics.
- Files created/modified in the M9 isolation repair are
  `src/localforge/supervisor/codex_astra_catalog.json`,
  `src/localforge/supervisor/codex_subscription.py`,
  `scripts/m9_codex_probe.py`, `tests/m9/test_codex_isolation_profile.py`,
  `tests/m9/test_codex_subscription.py`, `pyproject.toml`, plus this progress
  log and `implementation.md`. The source tree is still untracked in Git from
  prior milestones; no commit was made. `git diff --check` exited 0 but cannot
  inspect untracked source; Ruff, compileall and tests checked that source.
- Process audit: the live smoke process exited 0. Two resident Codex desktop
  processes appeared in `Get-Process`; no LocalForge Python, pytest, or
  llama-server process remained. Exact next action: begin M10 in a new turn by
  rereading `docs/localforge-approved-plan.md` M10 and inspecting current CLI,
  conductor, persistence and observability interfaces. Implement operation
  IDs, current-user IPC, status/reports and startup reconciliation; validate
  CLI/restart/crash/report tests and ensure `localforge resume <project>`
  refuses ambiguous publication or billing. Do not rerun the M9 live smoke.

### Final M9 allowlist audit (2026-10-01)

- Removed the obsolete desktop `0.155.0-alpha.16.3` hash because that binary
  was not requalified with the final catalog and is no longer installed.
  The final allowlist contains only the fully probed standalone `0.156.1` and
  current desktop `0.159.0` hashes. No additional model call was made.
- After that narrow security edit, focused M9 pytest exited 0: 65 passed in
  7.06s, JUnit `logs/m9-focused-final.xml`, SHA-256
  `50E9CB47035BA19BFD7DD194C3E923B93F93FA60E17962B5152EA69482C0D521`.
  Scoped Ruff and compileall exited 0. Offline wheel build with the existing
  workspace uv cache exited 0; log `logs/m9-wheel-final.log`, SHA-256
  `45575A549733CCE051310E08FD121CBAA878559033BB4F083217CE4FFC1B341D`.
  The final wheel `build/m9-profile-wheel-final/localforge-0.1.0.dev0-py3-none-any.whl`
  has SHA-256 `E23A89C35417E8E05457C3BF7ED1B9A9AE55BF82B78D388C4DAC8ED80A19E1FA`;
  archive inspection confirmed the pinned catalog is included and the
  obsolete hash is absent. The earlier full 432-pass regression still covers
  the functional code; the final edit only narrowed executable selection.
- M9 status remains `complete`. No M10 implementation started. Exact next
  action remains the M10 inspection and implementation step recorded above.

## 2026-10-01 — M10 started: CLI, recovery and operations

- Status: `in_progress`; M0–M9 remain complete. Reread approved M10 objective,
  validation and acceptance plus CLI IPC/restart rules. Inspected current
  CLI, owner lock, SQLite store/migrations, conductor, scheduler, planner,
  repository admission/publication, Sandbox lifecycle and M8 runtime wiring.
- Scope: current-user named-pipe control, durable operation receipts/version
  checks, CLI commands, real runtime wiring, startup recovery and JSON/human
  reports. No M11/MCP or benchmark work and no real model calls.
- Parallel assignments: `m10_ipc` owns pipe transport/tests; `m10_reports`
  owns reports/tests; `m10_recovery_audit` now implements recovery, immutable
  candidate records and durable Sandbox ownership after its read-only audit.
  Root owns control/CLI/runtime/operations documentation and integration tests.
- The audit found missing durable candidate descriptors and RAM-only Sandbox
  ownership. M10 will persist these before accepting candidates/starting
  guests, narrowly admit a READY publication for reconciliation and fence
  unresolved supervisor billing. These implement the approved recovery rules;
  no architecture deviation is proposed.
- Pending processes: no test/build/inference process launched for M10 yet;
  the three code agents above are active. Exact next action: implement the
  conductor control service and CLI against the typed pipe API, then run
  focused CLI/restart/crash/report tests, fix failures, run regression and
  packaging before closing M10. Do not repeat the M9 live smoke.

### M10 command/IPC/report checkpoint

- Added conductor-owned `control.py`, lazy qualified-runtime wiring in
  `runtime.py`, owner process `server.py`, and CLI `cli/commands.py` registered
  by `__main__.py`. Migration 2 adds durable control-operation receipts.
  Commands now carry UUID4 operation IDs, reject stale project versions,
  preserve immutable canonical task IDs and apply structured plans atomically
  in dependency order. Long-running operations return `accepted`; their
  completion/failure is observed through status/inspect, never retried blindly.
- Native current-user pipe gate passed 65 tests in 0.38s, JUnit
  `logs/m10-ipc-review-elevated.xml`, SHA-256
  `67D7AFE04E3285065791B2C017351670602CB1076454C1A08F905F351500D43C`.
  It uses explicit user SID ACLs, authenticates both peers, rejects remote
  clients and bounds JSON frames/timeouts. Tests required the normal user
  token because this restricted sandbox token cannot open that user's ACL.
- Report gate passed 25 tests; `logs/m10-reports-final.xml`. Reports include
  committed refs, checks, attempts, usage, budget reservations, escalation,
  recovery and attributable canonical autonomy, with bounded details and no
  raw logs/prompts. Ruff and compileall passed for those assigned components.
- Control/recovery/runtime are not yet accepted. Current pending work:
  separate-process CLI tests, command/restart/fence tests, full reopened
  publication crash tests, runtime pin and protected trial-verification tests.
  Parallel agents are working on these test gates. No model/guest was started;
  no M10 build process is pending. Exact next action: finish CLI startup/error
  handling, correct issues from the focused tests, then run the complete M10
  gate before full regression and offline wheel packaging.

### M10 recovery and runtime checkpoint

- Recovery gate passed 29 tests in 74.27s, JUnit
  `logs/m10-recovery-final.xml`, SHA-256
  `F86EAF506EFC4205B76F630D253528A23F4DCC821C289B92455DC23140F1241C`.
  M6/M7/repository regression passed 177 tests with the known symlink privilege
  skip in 158.67s, `logs/m10-recovery-regression.xml`, SHA-256
  `47723E28C9A6C670AA5460773B261904B0E227740661A0BE0F0FDFB8BF979DE9`.
  The final recovery gate adds the unique READY-intent-first ordering test.
- Candidate/frozen/exchange records are immutable and checksummed before
  acceptance. Resume reopens stale attempts with new IDs, stops only guests
  with request-bound durable ownership, fences RESERVED/UNKNOWN billing and
  reconciles exact publication intents. Ref/descriptor/ownership tampering
  refuses admission; candidate refs alone never establish success.
- Runtime now dispatches `run_check` to real protected Sandbox verification;
  integration trials and final checks bind exact attempt/tree/policy/runtime
  hashes. Final verification compares authoritative refs before and after
  checks. Owned model loading is lazy and starts only after recovery passes.
  Local settings outside the qualified provider/context/slot profile refuse
  explicitly. Git enables trusted `core.longpaths=true` for Windows paths.
- Production input counting uses the pinned local template/tokenizer without
  inference. The previous 100,000-byte agent ceiling is not treated as an
  actual model context cap: the adapter enforces configured 2,816 input tokens,
  preserves policy/source/latest tool results and drops only whole older
  exchanges with omitted hashes. Mocked token-limit gate: 24 passed in 0.26s,
  `logs/m10-token-limits.xml`, SHA-256
  `A70F98BFB7548B26D410B130156454FF256DCC1B8B06DF0032B9EBC2A78CA39F`.
- Control/CLI gates passed 26 and 73 tests before final lifecycle hardening,
  in `logs/m10-control-final.xml` and `logs/m10-cli-ipc-final.xml`. A real
  separate-process owner performed init, a reversed DAG plan, status and
  durable report, then exited cleanly without loading a model or guest.
  Current tests are extending DRAFT planning cancellation, pause/cancel
  drain completion, authenticated startup and report/verification bindings.
- No architecture deviation. Decisions preserve the approved conductor,
  named-pipe, local-worker, Sandbox and exception-only subscription design.
  Pending: focused final lifecycle/runtime/report/escalation gates, complete
  M10 suite, full regression, Ruff/compileall, offline wheel and operations
  guide. No real inference, guest or M9 smoke call has been made. Exact next
  action: finish the guide and focused fixes, then capture the M10/full-suite
  commands and artifacts before marking M10 complete.

## 2026-10-10 — M10 validation resumed

- M10 remains `in_progress`. The interrupted 2026-10-02 gate only recorded
  progress through 60% in `logs/m10-final-2026-10-02.log`; no completed JUnit
  or exit result is available, so it is not acceptance evidence. Process
  audit found no Python, pytest or llama-server process pending.
- `docs/operations.md` has been created with the command flow, qualified
  assets, operation retry/version rules, recovery fences, cancellation drain
  semantics and retained-artifact locations. Implementation scope is unchanged.
- Exact next action: run the complete M10 suite with verbose durable logging
  under the real user token, repair any failures, then run full regression,
  scoped Ruff, compileall and offline wheel packaging. No live supervisor or
  model smoke call is needed; M11 remains gated.

### M10 complete focused gate; regression/package gate in progress

- Complete M10 pytest exited 0: **239 passed in 147.91s**. Command:
  `.venv\Scripts\python.exe -m pytest -vv -p no:cacheprovider tests\m10 --basetemp build\m10-final-2026-10-10 --junitxml logs\m10-final-2026-10-10.xml *> logs\m10-final-2026-10-10.log`.
  Exec session `6556` completed. This replaces the incomplete October 2 gate.
- Reread the approved M10 requirements/acceptance. No workspace AGENTS.md was
  found outside ignored build/environment paths. CLI, restart, injected crash,
  reporting and current-user pipe tests pass; architecture is unchanged.
- Full offline regression started under the normal user token (required for
  Windows pipe/temp ACL validation), exec session `81831`. Exact command:
  `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp build\m10-regression-2026-10-10 --junitxml logs\m10-regression-2026-10-10.xml *> logs\m10-regression-2026-10-10.log; exit $LASTEXITCODE`.
- M10 remains `in_progress`. Exact next action: collect session `81831`, fix
  any regression failures, complete scoped Ruff/compileall/offline wheel
  inspection, then record hashes and process audit and close M10. M11 has
  not started. No live inference, Sandbox or supervisor call is needed.

### M10 queued-stop receipt repair

- Review found a concrete local lifecycle race: stopping a queued job before
  its coroutine starts could leave its receipt accepted indefinitely; a queued
  planning cancellation could still create the runtime. `control.py` now
  fails the original receipt deterministically before runtime creation for
  shutdown, pause and cancellation. Architecture and state transitions stay
  unchanged. Added three deterministic queued cancellation/shutdown cases in
  `tests/m10/test_control.py`.
- First focused test run failed only because the new assertion assumed a
  nested inspect envelope; corrected it to the existing documented response
  shape. The complete regression already running in session `81831` collected
  the pre-repair code; run the final M10 suite again after it completes.
- Scoped Ruff over all new M10 components/tests and six modified existing
  components passed. Broad legacy lint reports 45 import-order and seven
  unused-import warnings in earlier milestone files; no unrelated cleanup.
  Compileall passed. Restricted-token wheel build failed WinError 5 on its
  temp directory; offline normal-token build and archive inspection passed.
- Exact next action: finish regression, rerun all M10 tests with the receipt
  fix, rebuild the wheel after that source change, then save final evidence.

- Final M10 receipt gate is running as exec session `82320`:
  `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\m10 --basetemp build\m10-final-receipts-2026-10-10 --junitxml logs\m10-final-receipts-2026-10-10.xml *> logs\m10-final-receipts-2026-10-10.log; exit $LASTEXITCODE`.
  Full pre-repair regression session `81831` is also still running.
- Final scoped Ruff (new M10 files/tests plus modified existing files) and
  compileall exited 0, logs `logs/m10-ruff-final-2026-10-10.log` and
  `logs/m10-compileall-final-2026-10-10.log`. Final offline wheel exited 0 in
  1.69s with `UV_CACHE_DIR=build/uv-cache`:
  `.tools\uv\bin\uv.exe build --wheel --offline --out-dir build\m10-wheel-final-2026-10-10`.
  Log: `logs/m10-wheel-final-2026-10-10.log`. Archive inspection exited 0;
  required modules/catalog, entrypoint, ZIP integrity and exact updated
  control source match pass. Evidence: `logs/m10-wheel-inspection-final-2026-10-10.json`.
  Wheel SHA-256: `7910816580D0CC185CBDDFE64523092BEDE2EDECE8E388E9439C820E72D4C1AB`.

## 2026-10-10 16:12 +05:00 — M10 complete

- Status: `complete`. Approved M10 command/IPC, recovery, crash and report
  acceptance gates pass. M0–M9 remain complete; M11 has not started. Approved
  plan hash is unchanged:
  `A45E8FFB31131B0F12606A233CECC54937E5C647011C96A0217896DEFB78E302`.
- Files created for M10:
  `src/localforge/cli/{__init__,commands}.py`,
  `src/localforge/conductor/{control,server,runtime,ipc,recovery,recovery_records,token_limits,escalation}.py`,
  `src/localforge/observability/reports.py`, `docs/operations.md`,
  `tests/m10/__init__.py` and
  `tests/m10/{test_cli,test_control,test_ipc,test_recovery,test_runtime,test_reports,test_token_limits,test_operational_escalation}.py`.
  Existing files modified:
  `src/localforge/__main__.py`, `src/localforge/persistence/migrations.py`,
  `src/localforge/repository/{manager,_git}.py`,
  `src/localforge/conductor/service.py`, `src/localforge/sandbox/windows.py`,
  `implementation.md` and this log. Evidence and wheel output are retained
  under `logs/` and `build/`.
- Behavior: CLI command set uses authenticated current-user Windows pipes;
  only the conductor owns SQLite/Git. Operation IDs, request hashes, project
  versions and durable receipts prevent duplicate/stale mutation. Async jobs
  report acceptance separately from outcome. Plans freeze canonical IDs and
  dependencies atomically. Pause/cancel drain old work, including queued-stop
  races; shutdown stops admission and releases owned resources.
- Recovery validates durable worktree, snapshot, candidate and Sandbox
  ownership records; interrupts stale attempts, reconciles exact publication
  intents and refuses changed refs or unresolved billing without replaying
  supervision. Lazy runtime loading follows recovery. Input token counting,
  protected trial/final verification and exceptional escalation are bounded
  and tested with mocks. Status/reports preserve measured evidence and
  attributable autonomy without exposing raw prompts/logs.
- Final validation, all from `D:\003-Work\007-Agentic_Handler`:
  - Complete pre-repair M10 gate: 239 passed, exit 0, 147.91s; session `6556`.
  - Full regression command recorded above: **671 passed, 1 skipped**, exit 0,
    251.18s; session `81831`; logs
    `logs/m10-regression-2026-10-10.{log,xml}`. The skip is the existing
    physical symlink test requiring a Windows privilege. JUnit SHA-256:
    `C8C720AB75522A5BC2BA0AE2204BBB5A40131B65E5B915537A489DD36CAE418C`.
    This run collected before the final queued-stop repair.
  - Final M10 command recorded above: **242 passed**, exit 0, 152.54s; session
    `82320`; logs `logs/m10-final-receipts-2026-10-10.{log,xml}`. This complete
    M10 rerun includes the last receipt fix. JUnit SHA-256:
    `D51E66A6151B38A6BA15A4FCC270ABDF708104973E2735967D624F6C8971E61D`.
  - Final scoped Ruff command (exit 0):
    `build\m6-runtime\ruff\ruff.exe check src\localforge\cli src\localforge\conductor\control.py src\localforge\conductor\server.py src\localforge\conductor\runtime.py src\localforge\conductor\ipc.py src\localforge\conductor\recovery.py src\localforge\conductor\recovery_records.py src\localforge\conductor\token_limits.py src\localforge\conductor\escalation.py src\localforge\observability\reports.py src\localforge\__main__.py src\localforge\persistence\migrations.py src\localforge\repository\manager.py src\localforge\repository\_git.py src\localforge\conductor\service.py src\localforge\sandbox\windows.py tests\m10 --select E4,E7,E9,F,I`.
    Log `logs/m10-ruff-final-2026-10-10.log`, duration under 1s.
  - `.venv\Scripts\python.exe -m compileall -q src tests`, exit 0, 0.11s;
    log `logs/m10-compileall-final-2026-10-10.log`.
  - Final offline wheel build/inspection recorded above exited 0. Isolated
    Python CLI-help smoke imported the final wheel explicitly via sys.path,
    verified package origin and ran `localforge.__main__ --help`; exit 0,
    0.29s, `logs/m10-wheel-cli-2026-10-10.log`. No daemon/runtime was started.
  - `git diff --check`, exit 0; `logs/m10-diff-check-2026-10-10.log`. Source is
    still untracked, so this check does not cover it; scoped Ruff, compileall,
    tests and wheel/source comparison do. No commit was made.
- Evidence manifest: `logs/m10-acceptance-2026-10-10.json` records artifact
  sizes/hashes and JUnit counts/timing. SHA-256:
  `917BD609687CB9E734EB70F390266216306B38A3E2A94007610B5EFDE7E8E7B1`.
  Operations guide SHA-256:
  `54646CC35CCFC391EEEE349D1F852B6277205F98DEBF42F24FE10262F2C484A6`.
  Final wheel and SHA are recorded immediately above; it includes all new
  modules, the qualified supervisor catalog and CLI entrypoint.
- Process audit: restricted-token WMI denied access, so repeated the read-only
  query under the normal user token with terminating errors enabled. It
  succeeded: **no Python, pytest or llama-server process remains**; all three
  exec sessions completed exit 0. Evidence
  `logs/m10-process-audit-2026-10-10.json`, SHA-256
  `830BC2C736049994E29849F28C6B7B3B10105CD605457F02CBD5E9BAE4F55533`.
- Deviations: none in M10. Existing M6 isolation and M9 subscription decisions
  remain as recorded. Local lifecycle repairs, exact tokenizer enforcement
  and durable recovery records implement the existing approved requirements.
- Known issues/limits: one host symlink-privilege skip; 52 broad legacy Ruff
  import/unused-import warnings outside the scoped M10 changes; artifacts are
  retained without recursive cleanup; UNKNOWN billing needs evidence-based
  operator resolution; orphan model ports need process identity review;
  exceptional cloud decisions remain advisory pending operator authorization.
  M10 validation made **zero real model, Sandbox or supervisor calls**.
  The new runtime wiring is tested with mocks and pinned M6/M8 components;
  representative live release benchmarks remain the approved M11 gate.
- Exact next action: in the next authorized implementation turn, reread
  approved M11 and V0.1 definition of done; inspect CLI/IPC and prior M8
  qualification evidence; implement the minimal MCP stdio surface delegating
  to conductor IPC, followed by deterministic protocol/security tests and
  the approved frozen-project benchmark harness. Preserve canonical IDs;
  do not repeat M9's authorized live smoke. Stop here at the M10 boundary.

## 2026-10-10 — M11 started: MCP, benchmarks and release gate

- Status: `in_progress`. Reread approved sections 19, 23, M11 and the V0.1
  definition of done. Verified M10 handoff and unchanged untracked source tree.
  No applicable AGENTS.md found. No completed M8/M9 live smoke will be repeated.
- Inspected CLI, pipe request/response, control receipts, configuration,
  reports, trusted Python profiles, M8 end-to-end script and qualification.
  Read the primary MCP 2025-11-25 transport/lifecycle/tools specification.
- First scope: stdlib-only bounded JSON-RPC stdio server exposing exactly the
  nine approved tools, forwarding all domain work to the current-user pipe.
  It must not own SQLite, Git, filesystem tools or a child process launcher.
  Add narrow conductor support for project-scoped task inspection, bounded
  failure retrieval and stricter per-project budget overrides. No framework.
- Planned files: `src/localforge/mcp/{__init__,server,transport}.py`,
  `src/localforge/benchmarks/{__init__,harness}.py`, frozen project fixtures,
  `docs/benchmarks.md`, `tests/m11/*`; narrow updates to control/entrypoint/
  package data and operations docs as required. Architectural source unchanged.
- Pending processes: none launched yet. Exact next action: implement and
  verify MCP protocol/tool/IPC boundaries first, then freeze benchmark
  manifests and implement resumable comparisons and release evidence.

### M11 MCP gate complete; benchmark gate remains

- Added bounded UTF-8 newline JSON-RPC stdio transport and the exact nine
  approved MCP tools in `src/localforge/mcp/{__init__,transport,server}.py`;
  added `localforge mcp --state-root ...` entrypoint. No SDK/framework added.
  MCP only sends authenticated pipe requests to an already running conductor;
  no direct SQLite/Git, arbitrary file access or process launch capability.
- Added project-scoped task inspection, bounded failures with safe check
  artifact refs, safe operation summaries and strict project budget overrides
  clamped to conductor caps. Default supervision remains explicit opt-in.
  Exact request IDs/version retries preserve UNKNOWN outcomes; duplicate RPC
  IDs replay cached results or fail closed, never repeat a mutation.
- Initial focused gate: 85 passed / three test-fixture failures (missing
  required response status and reused initialization ID); corrected those
  assertions/fixtures. Second gate: 103 passed in 38.46s. Final gate:
  `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\m11 tests\m10\test_control.py tests\unit\test_config.py --basetemp build\m11-mcp-final --junitxml logs\m11-mcp-final.xml *> logs\m11-mcp-final.log; exit $LASTEXITCODE`.
  Exit 0, **107 passed in 38.69s**, exec session `2083` complete. Includes a
  separate isolated-Python stdio process crossing the native authenticated
  pipe. Scoped Ruff and compileall passed. Normal Windows token was required
  for native pipe/subprocess/temp ACL checks. No live inference or cloud call.
- Benchmark inspection: M8 qualified only the base pytest/Ruff offline runtime;
  FastAPI/Pydantic dependencies are absent there. Two inference slots remain
  unpromoted. Keep missing measurements unavailable; never label mocks as live
  benchmark success. No architecture deviation proposed.
- M11 remains `in_progress`. Exact next action: freeze the three representative
  project manifests/canonical task IDs and protected acceptance contracts;
  implement the resumable comparison/evidence harness and its tests. Verify
  required offline environments before real project repetitions.

### M11 frozen fixtures and resumable harness checkpoint

- Frozen `expense_cli` (5 tasks), `url_shortener` (10) and `job_service` (18)
  manifests in `src/localforge/benchmarks/projects/*.json`; exact file SHA-256
  pins are in `benchmarks/catalog.py`. Fixture freeze exited 0:
  `.venv\Scripts\python.exe scripts\freeze_m11_benchmarks.py *> logs\m11-fixture-freeze.log`.
  Do not rerun the builder: manifests already exist and it refuses overwrites.
- Added `benchmarks/harness.py` with 72 default matrix repetitions, atomic
  journal/checkpoints, exact fixture/configuration/canonical identity checks,
  immutable completed results, explicit live/simulated labeling, missing-metric
  nulls and a release gate that cannot pass mocks or partial coverage. The live
  executor owns conductor state and Git; generated checks remain Sandbox-only.
- Trusted optional check profile/PlanCompiler injection lets the benchmark
  conductor freeze IDs and protected per-task commands. Trial checks include
  normal checks plus the candidate and previously integrated contracts; final
  verification covers the complete profile. Normal operational defaults remain
  unchanged. Added `docs/benchmarks.md`, updated operations and package data.
- Validation command:
  `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\m11 tests\m10\test_control.py tests\m10\test_runtime.py tests\unit\test_config.py --basetemp build\m11-benchmark-first --junitxml logs\m11-benchmark-first.xml *> logs\m11-benchmark-first.log; exit $LASTEXITCODE`.
  Exit 0, **156 passed in 98.57s**, session `44464` complete. Scope includes
  immutable fixture contracts, journal crash/recovery, canonical identities,
  native MCP IPC, budget/task boundaries and runtime regression. Scoped Ruff
  and compileall exited 0. No real cloud/Sandbox/inference calls in these tests.
- Remaining gates: real representative repetitions, FastAPI offline environment
  qualification, queue/cold-start/output-rate/peak-resource/cancellation/recovery
  measurements, full security/recovery regression and final packaging. M11
  remains `in_progress`; no architecture deviation and no release claim.
- Exact next action: start one bounded real local expense-tracker repetition
  (one worker, reviewer enabled, supervisor disabled) using the qualified assets;
  save its process/log/record. Run full regression independently, repair concrete
  failures and continue from journal checkpoints without redoing completed work.

- Live first expense repetition running, exec session `63311`:
  `.venv\Scripts\python.exe -m localforge.benchmarks.harness --root build\m11-live --assets-root . --project expense_cli --workers 1 --reviewer enabled --supervisor disabled --max-trials 1 *> logs\m11-live-expense-w1-r1-first.log; exit $LASTEXITCODE`.
  Journal: `build/m11-live/expense_cli/w1-s1-r1-a0/r001/record.json`.
  This is new M11 measurement, not a repeated M8/M9 smoke. Cloud is disabled.
- Full offline regression running independently, exec session `43880`:
  `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp build\m11-full-first --junitxml logs\m11-full-first.xml *> logs\m11-full-first.log; exit $LASTEXITCODE`.
  Both require the normal Windows user token. Exact next action: collect
  these sessions and inspect their durable logs/journal before launching
  another repetition. Never assume an accepted operation has completed.

### 2026-10-10 — M11 regression and live diagnostic checkpoint

- Status: `in_progress`. Full regression session `43880` completed: **755 passed,
  1 known Windows symlink skip in 295.83s**; logs `logs/m11-full-first.{log,xml}`.
  This gate predates the instrumentation and failure-budget changes below.
- Modified `agents/worker.py`, `conductor/{service,runtime}.py` and
  `sandbox/windows.py`: retain parsed actions on semantic rejection, write
  bounded private model exchange audits, emit safe response counters and tool
  error classes, measure decoding-slot queue time and successful `wsb start`
  latency. Raw prompts/tool transcripts stay in private artifacts, outside MCP.
- Focused command: `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\m10\test_runtime.py tests\m5\test_worker.py tests\m7 tests\m6 --basetemp build\m11-audit-first --junitxml logs\m11-audit-first.xml *> logs\m11-audit-first.log; exit $LASTEXITCODE`.
  Exit 0, **79 passed in 57.62s**, session `60731` collected and complete.
- Worker now stops after three identical failed tool requests against unchanged
  source, preserving scopes and hash bindings; distinct requests retain separate
  budgets. Command: `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\m5\test_worker.py --basetemp build\m11-tool-budget --junitxml logs\m11-tool-budget.xml *> logs\m11-tool-budget.log; exit $LASTEXITCODE`.
  **15 passed in 0.70s**, XML/log complete. Scoped Ruff and compileall passed.
- `implementation.md` now reflects M11 in progress. Pending process: live
  benchmark **63311**, original command/journal above. It imported the code before
  these diagnostic changes; do not duplicate it or retrofit its measurements.
  Read-only observation `logs/m11-live-observation-current.json`: two tasks
  blocked, one active, two pending; repeated `apply_patch` tool errors. No cloud.
- Earlier read-only queries used nonexistent `type`/`seq` columns; corrected to
  `event_type`/`sequence`. These observation failures did not mutate state.
- Deviations: none. Known gates remain live acceptance and complete metrology,
  offline FastAPI environment, comparisons and packaging. Exact next action:
  connect safe telemetry to the benchmark exporter with coverage/privacy tests;
  collect the existing live process before another repetition. Never count absent
  or old-schema instrumentation as measured zero.

### 2026-10-10 17:28 +05 — M11 measured exporter and comparison provenance

- Status: `in_progress`. Added `benchmarks/{telemetry,resources}.py`; modified
  `benchmarks/harness.py`, `conductor/runtime.py`, `docs/benchmarks.md`; added
  `tests/m11/{test_telemetry,test_resources,test_runtime_metrics}.py` and expanded
  `test_benchmarks.py`. Updated implementation handoff. Architecture unchanged.
- Exporter joins safe response/audit counters by attempt and role, verifies
  queue/Sandbox coverage, and retains unavailable values for old or interrupted
  streams. Provider latency/output tokens produce effective call throughput.
  Resource sampler uses fixed Win32 queries and absolute System32 NVIDIA command;
  nominal two-second whole-host/one-GPU sampled peaks include background load.
  Durable completion markers, device consistency and sample bounds prevent false
  claims after interruption. No generated code or tests run on the host.
- Live host probe initially lacked VRAM: the NVIDIA driver returned exit 255
  without `ProgramFiles`/`ProgramW6432`. Fixed the narrow OS metadata allowlist;
  no credential environment is forwarded. Read-only probe now reports RAM/CPU
  and GPU used/free memory. Evidence `logs/m11-{host-probe-live-final,gpu-environment-diagnostic}.json`.
- Live trial `63311` completed exit 1 (full release coverage not met), with a
  complete unsuccessful result: **0/5 locally completed, 12 attempts, 1494.62s,
  1,018,740 input / 60,800 output local tokens, zero supervisor calls/cost**.
  Frozen record/report retained at the original paths; no Sandbox verification
  was reached. Do not rerun r001 or reinterpret its absent telemetry as zero.
- Intermediate validation failures repaired: first telemetry assertions omitted
  the base schema version (93 passed/2 failed); audit test called nonexistent
  build_report instead of status (147 passed/1 failed); fingerprint helper used
  the wrong safe-read tuple member and model-only serializer (109 passed/3 failed).
  These were local fixture/helper errors; no architectural change or escalation.
- Passed gates: `logs/m11-measurements-third.{log,xml}` **109 passed/20.44s**;
  `logs/m11-measurements-final.{log,xml}` **28 passed/4.97s**;
  `logs/m11-provenance-fixed.{log,xml}` **112 passed/20.69s**, exit 0 collected.
  Exact commands follow the same pytest flags, with corresponding `--basetemp
  build/<log-stem>` and `--junitxml logs/<log-stem>.xml`, selecting tests/m11
  except measurements-final which selects its three measurement test modules.
- New live records pin all Python implementation bytes and base settings;
  changed pins refuse resume before side effects. Release requires uniform pins,
  full 72-trial coverage, measured fields and successful recovery/cancellation.
  Implementation is checked again before exporting a live result. Existing
  legacy/failed results remain immutable and cannot satisfy that comparison gate.
- Pending process: focused comparison gate `52838`, command
  `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\m11 --basetemp build\m11-comparison-gate --junitxml logs\m11-comparison-gate.xml *> logs\m11-comparison-gate.log; exit $LASTEXITCODE`.
  No model process remains from first benchmark. Exact next action: collect the
  focused gate, then start one separate diagnostic expense trial with new audits
  (cloud disabled) and full regression. Do not edit implementation while that
  live trial runs; inspect its private audit locally to identify patch rejection.

### 2026-10-10 17:34 +05 — M11 live rejection isolated, local grammar repair

- Comparison gate `52838` completed exit 0: **117 passed in 31.08s**,
  `logs/m11-comparison-gate.{log,xml}`. Full measured regression `45494`
  completed exit 0: **793 passed, 1 known symlink skip in 281.28s**,
  `logs/m11-full-measured.{log,xml}`. That full gate predates the grammar and
  journal repair below. No cloud calls in regression.
- Diagnostic trial `12882` completed exit 1 and is retained under
  `build/m11-diagnostics-2026-10-10/expense_cli/w1-s1-r1-a0/r001`:
  **0/5 completed, 12 attempts, 133.90s**, 88,794 input/6,078 output local tokens,
  zero supervisor calls/cost. Compared with the first pilot, repeated-error
  stopping reduced wasted local turns. Queue 0ms; 66 resource samples; peak
  GPU 6592MiB/minimum free 1216MiB; RAM 28,924,731,392 bytes; CPU 18.76%.
  These whole-host diagnostic samples include concurrent regression load and
  cannot establish comparative performance or two-slot promotion.
- Diagnostic command was `.venv\Scripts\python.exe -m localforge.benchmarks.harness --root build\m11-diagnostics-2026-10-10 --assets-root . --project expense_cli --workers 1 --reviewer enabled --supervisor disabled --max-trials 1 *> logs\m11-expense-diagnostic-audits.log; exit $LASTEXITCODE`.
  Full regression command was `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp build\m11-full-measured --junitxml logs\m11-full-measured.xml *> logs\m11-full-measured.log; exit $LASTEXITCODE`.
- Evidence: `logs/m11-patch-rejection-evidence.json` shows flat
  `{path,operation,content}` arguments repeatedly rejected as `invalid_request`;
  approved apply_patch requires `{expected_source_hash,edits}`. No path/scope/hash
  policy relaxation is justified. `tools/registry.py` now binds each of the seven
  tool names to its existing typed argument schema for provider generation;
  patch operation branches preserve create/update/delete preimage requirements
  and pin expected_source_hash to the trusted session value. Worker uses this
  provider-neutral schema, while the broker independently validates every call.
  Added `tests/m11/test_worker_grammar.py`; no framework/dependency or redesign.
- Grammar-focused command `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\m11\test_worker_grammar.py tests\m5 tests\m7 --basetemp build\m11-grammar-first --junitxml logs\m11-grammar-first.xml *> logs\m11-grammar-first.log; exit $LASTEXITCODE`.
  Exit 0, **49 passed in 7.41s**. Scoped Ruff passed after two unused imports removed.
- Live result exposed a journal bug: success copied the original record over newer
  executor checkpoints, losing top-level provenance pins. Fixed success to reload
  the latest durable checkpoint and verify result pins before completion; added a
  regression. Retained diagnostic result pins remain correct; its historical
  top-level null pins are not retroactively rewritten.
- Pending: typed gate command `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\m11 tests\m5 tests\m7 --basetemp build\m11-typed-gate --junitxml logs\m11-typed-gate.xml *> logs\m11-typed-gate.log; exit $LASTEXITCODE`.
  Exact next action: collect that gate, then run a new bounded typed-grammar trial
  under a separate root and final full regression. Prior model processes ended;
  no pending live model job. No architectural deviation; M11 remains in progress.

### 2026-10-10 — M11 packaged checkpoint and broker-state grammar

- Typed gate `11440` completed exit 0: **167 passed in 44.68s**,
  `logs/m11-typed-gate.{log,xml}`. Typed trial `52757` completed exit 1 with
  0/5 tasks and 12 attempts in 79.90s, zero cloud calls, durable top-level/result
  provenance pins matching. Root `build/m11-typed`, log
  `logs/m11-expense-typed-first.log`; do not rerun its completed r001.
  Actual tool arguments are now valid. Audits show repeated `read_file` on
  missing future source files (`not_found`), not the earlier flat patch schema.
  Bounded evidence `logs/m11-typed-rejection-evidence.json` excludes model content.
- Full regression `7162` completed: **797 passed, 1 known symlink skip in
  292.91s**, `logs/m11-full-typed.{log,xml}`. Command:
  `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp build\m11-full-typed --junitxml logs\m11-full-typed.xml *> logs\m11-full-typed.log; exit $LASTEXITCODE`.
  This gate predates the broker-state grammar change below.
- Offline wheel build passed:
  `$env:UV_CACHE_DIR='D:\003-Work\007-Agentic_Handler\build\uv-cache'; .tools\uv\bin\uv.exe build --wheel --offline --out-dir build\m11-wheel-checkpoint-2026-10-10 *> logs\m11-wheel-checkpoint.log; exit $LASTEXITCODE`.
  Wheel SHA-256 `cb4e62930b62656385b1fa2c8a070229f5025bf5b2b5a5de5468b1b51770af5f`.
  Added `scripts/inspect_m11_wheel.py`; isolated inspection confirmed packaged
  MCP/harness/metrology, all three pinned JSON fixtures, seven typed tool branches
  and CLI/MCP/benchmark help, with only existing Pydantic production dependency.
  Command `.venv\Scripts\python.exe -I scripts\inspect_m11_wheel.py build\m11-wheel-checkpoint-2026-10-10\localforge-0.1.0.dev0-py3-none-any.whl *> logs\m11-wheel-inspection.log; exit $LASTEXITCODE`.
  Exit 0; this wheel predates the broker-state change and is a checkpoint only.
- Modified `tools/{registry,executor}.py`, `agents/worker.py`, `conductor/runtime.py`
  and grammar tests: broker now verifies current workspace under its operation
  lock before producing finite existing-file read candidates and task-approved
  check IDs. Worker does no direct filesystem access. Missing future files cannot
  be generated as read requests; actual broker validation remains authoritative.
  Empty candidate lists remove impossible branches. Local metadata has its own
  bounded 30s deadline, preserving independent model timeout behavior.
- First broker gate: 85 passed/1 failure because the 10ms provider-timeout test
  expired during metadata acquisition before inference/audit; fixed the separate
  local metadata deadline. Unrelated Ruff import edits to tools/contracts.py and
  tools/__init__.py were restored by comparison with the retained wheel. Scoped
  checks apply only to changed files. No architecture deviation.
- Pending: broker gate `84489` collected exit 1. Fixed gate is running:
  `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\m11\test_worker_grammar.py tests\m5 tests\m7 tests\m10\test_runtime.py --basetemp build\m11-broker-grammar-fixed --junitxml logs\m11-broker-grammar-fixed.xml *> logs\m11-broker-grammar-fixed.log; exit $LASTEXITCODE`.
  Exact next action: collect fixed gate, run one new bounded broker-grammar
  diagnostic and verify actual progress before another comparison. Preserve all
  previous complete failures. Final full regression/wheel must reflect final code.
- Other approved gates remain: successful representative comparisons, offline
  FastAPI qualification and live cancellation/recovery. Package indexes were
  inspected read-only; no dependencies downloaded/installed and no base M6 image
  modified. Approved-plan SHA-256 remains unchanged. M11 is not complete.

### 2026-10-10 — M11 workspace constraints and separate guest environment

- Fixed broker gate `24714` passed **86 tests/55.51s**, exit 0;
  `logs/m11-broker-grammar-fixed.{log,xml}`. Broker trial `29541` completed exit 1:
  0/5 tasks, 12 attempts/78.79s, no cloud. Evidence showed missing-directory
  listing loops after file-read constraints. Extended generation candidates to
  existing directory/search paths too; **51 tests/8.24s**, exit 0,
  `logs/m11-existing-paths.{log,xml}`.
- Full broker regression `56328` collected exit 0: **799 passed, one known
  symlink skip/292.23s**, `logs/m11-full-broker.{log,xml}`; command
  `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp build\m11-full-broker --junitxml logs\m11-full-broker.xml *> logs\m11-full-broker.log; exit $LASTEXITCODE`.
  This gate predates directory/write-scope refinements below.
- Finite-path trial `85859` completed exit 1, retained in `build/m11-paths`:
  0/5 tasks, 12 attempts/283.45s, zero cloud. It reached correctly bound patches
  targeting protected `tests/test_baseline.py`; broker rejected them as required.
  Safe evidence `logs/m11-paths-patch-evidence.json`. Successful read loops also
  exhausted local turn limits. No protected file was modified.
- Narrowed generation to existing approved write-scope patterns. Update/delete
  branches exist only for verified writable files and bind each exact preimage;
  a task with no existing writable files can generate only create edits. Broker
  remains authoritative and context/inference limits stay unchanged. Modified
  `tools/{registry,executor}.py`, expanded grammar tests. Scope-focused command
  `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\m11\test_worker_grammar.py tests\m5 tests\m7 tests\m10\test_runtime.py --basetemp build\m11-write-grammar --junitxml logs\m11-write-grammar.xml *> logs\m11-write-grammar.log; exit $LASTEXITCODE`.
  **88 passed/55.59s**, session `2990` collected exit 0; scoped Ruff passed.
- Added approved guest-only pins `docs/benchmarks-fastapi.in` and hashed lock
  `docs/benchmarks-fastapi.lock.txt`, SHA-256
  `e83501252afe21146d490e3f125f9b8dd8ee0f8dc457bfe9591d3ef1631c7f3b`.
  Public PyPI metadata evidence `logs/m11-offline-package-metadata.json`.
  Command `$env:UV_CACHE_DIR='D:\003-Work\007-Agentic_Handler\build\uv-cache'; .tools\uv\bin\uv.exe --no-config pip compile docs\benchmarks-fastapi.in --generate-hashes --python-version 3.12 --python-platform x86_64-pc-windows-msvc --only-binary :all: --default-index https://pypi.org/simple --output-file docs\benchmarks-fastapi.lock.txt *> logs\m11-fastapi-lock.log; exit $LASTEXITCODE` passed exit 0.
- Added `scripts/prepare_m11_fastapi_runtime.py`; command
  `.venv\Scripts\python.exe scripts\prepare_m11_fastapi_runtime.py *> logs\m11-fastapi-runtime-preparation.log; exit $LASTEXITCODE`.
  Session `62272` collected exit 0. New candidate image `build/m11-runtime-fastapi`:
  4200 files/106,774,639 bytes, hash
  `d46798fee5699755a7b5c708254651827e3ce2f7b8502e4ab2f703e752affb58`;
  manifest hash `a55a3965879b5830ddf110d5a092060edd349da5d78afd90558ff4d2eb1dee41`.
  Base M6 hash reverified unchanged. Fifteen binary guest dependencies installed;
  production .venv/uv.lock and approved base image untouched. Candidate not admitted.
- Added `scripts/qualify_m11_fastapi_runtime.py`: fixed FastAPI/Pydantic/HTTPX
  in-process test plus existing M6 isolation checks, all Sandbox-only. Pending
  live security/API qualification **60613**, command
  `.venv\Scripts\python.exe scripts\qualify_m11_fastapi_runtime.py --runtime-root build\m11-runtime-fastapi --state-root build\m11-fastapi-qualification --security *> logs\m11-fastapi-live-security.log; exit $LASTEXITCODE`.
  No cloud/model process is pending. Current implementation handoff/docs updated.
- Deviations: none. Exact next action: collect candidate image qualification;
  validate fresh scope-constrained diagnostic, refresh full regression/wheel,
  then implement explicit trusted image selection only after live gate passes.
  Successful benchmark matrix and live cancellation/recovery remain required.

### 2026-10-10 — M11 scoped regression and FastAPI isolation gate collected

- Collected final scoped regression `3970`, exit 0: **801 passed, one known
  Windows symlink privilege skip / 290.21s**. Logs:
  `logs/m11-full-scoped.{log,xml}`. This includes the verified path, check-ID,
  write-scope and patch-preimage generation constraints.
- Offline scoped wheel build and wheel inspection passed. Artifact:
  `build/m11-wheel-scoped-2026-10-10/localforge-0.1.0.dev0-py3-none-any.whl`, SHA-256
  `b3f4ab1a84d7dfa2991c6e1551f54f7c1806877901e20ba745ff465d264cb0e5`;
  `logs/m11-wheel-scoped-inspection.log`. Development checkpoint, not a release.
- First FastAPI qualification `60613` failed only the fixed security fixture's
  extra blank line in Ruff; compileall and API/isolation pytest passed. Wrapper
  normalized that trusted fixture without changing the original M6 script/image.
  Rerun command:
  `.venv\Scripts\python.exe scripts\qualify_m11_fastapi_runtime.py --runtime-root build\m11-runtime-fastapi --state-root build\m11-fastapi-qualification-fixed --security *> logs\m11-fastapi-live-security-fixed.log; exit $LASTEXITCODE`.
  Finished: **all three commands pass**, run
  `7a637597-07a6-4fdc-8748-471f41027b93`, image hash
  `d46798fee5699755a7b5c708254651827e3ce2f7b8502e4ab2f703e752affb58`.
  No Sandbox/model process remained when checked. Resource/tamper qualification
  and explicit trusted selection remain before benchmark admission.
- Fresh scoped diagnostic launched, pending session **55842**, command:
  `.venv\Scripts\python.exe -m localforge.benchmarks.harness --root build\m11-scoped --assets-root . --project expense_cli --workers 1 --reviewer enabled --supervisor disabled --max-trials 1 *> logs\m11-expense-scoped-first.log; exit $LASTEXITCODE`.
  Do not edit production Python while it runs; code/settings pins protect the
  comparison. Previous diagnostic roots are complete and must not be replayed.
- Deviations: none. Approved-plan hash reverified unchanged. Exact next action:
  collect scoped diagnostic and inspect safe action/error evidence; finish new
  image resource/tamper checks, then admit explicit trusted image selection.
  Successful repetitions and measured cancellation/recovery still block M11.

### 2026-10-10 — M11 live recovery and verified repair feedback

- Scope diagnostic `55842` made accepted patches and reached real Sandbox
  verification. A generated float/Decimal API mistake failed the protected
  amounts contract. Found a concrete local implementation defect: run_check
  supplied only artifact hashes, leaving workers unable to read test failures.
  Later checks showed additional generated-code errors; no acceptance pass.
- Converted this diagnostic into a deliberate crash/recovery probe rather than
  spending its remaining turns. Verified exact owned process identities before
  stopping conductor PID 38420 and model PID 39164. Evidence
  `logs/m11-scoped-crash.json`; session 55842 collected exit -1. Its journal is
  interrupted, not a completed performance trial. Do not resume this root after
  source changes; retain it as recovery evidence, use a fresh diagnostic root.
- Added `scripts/recover_m11_diagnostic.py`; command
  `.venv\Scripts\python.exe scripts\recover_m11_diagnostic.py --state-root build\m11-scoped\expense_cli\w1-s1-r1-a0\r001\state --project 9f7d9960-17b4-48ac-bf96-0d8fd0c13f99 *> logs\m11-scoped-crash-recovery.log; exit $LASTEXITCODE`.
  Exit 0: interrupted attempt fenced, task restarted, repository admitted,
  repeated recovery idempotent, no inference/cloud started. Guest had already
  drained before the injected crash, so this does not prove live guest teardown
  during a crash or populate every trial's recovery/cancellation metrics.
- Added Verifier.output_excerpt and run_check feedback fields, with at most 512
  UTF-8 bytes per output stream, exact content-addressed path/size/hash checks,
  redaction handling and original artifacts preserved. Recording adapter forwards
  the interface. Output remains untrusted evidence, never host-executed code or
  authority. Modified verification/engine.py and conductor/runtime.py.
- Added deterministic observation-loop guard in agents/worker.py: three identical
  successful reads/checks on unchanged source stop locally. A source mutation
  permits fresh observations; repeated failed tool guard remains independent.
  Expanded tests; long-history test explicitly chooses its larger bounded limit.
- Red test gate reproduced missing feedback (5 failed/1 passed); initial fixed
  gate **60 passed/50.47s**, logs `m11-feedback-fixed.{log,xml}`. Loop gate
  **97 passed/57.68s**, session 21124; logs `m11-feedback-loop.{log,xml}`.
  Subsequent changes honor redaction/limits and pin a configurable 1..7200s
  diagnostic deadline into comparison settings provenance. Scoped Ruff passed.
- FastAPI resource probe session 88761 collected exit 0; command
  `.venv\Scripts\python.exe scripts\qualify_m11_fastapi_runtime.py --runtime-root build\m11-runtime-fastapi --state-root build\m11-fastapi-resource --resource *> logs\m11-fastapi-resource.log; exit $LASTEXITCODE`.
  Run `a5934f4c-5732-4fdd-9e8b-67d00f52e646`: memory/process limits, timeout,
  stdout truncation and process-tree stop passed. Eight sequential tamper probes
  pending session **73480**, cases source/runtime/request_hash/policy_hash/nonce/
  command_descriptor/runner_binary/result_hash, each command
  `.venv\Scripts\python.exe scripts\qualify_m11_fastapi_runtime.py --runtime-root build\m11-runtime-fastapi --state-root build\m11-fastapi-tamper-<case> --tamper <case> *> logs\m11-fastapi-tamper-<case>.log`.
  Stop sequence on any nonzero exit; collect existing logs before rerunning.
- Final focused regression pending **89925**:
  `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\m11 tests\m5 tests\m6 tests\m7 tests\m10\test_runtime.py --basetemp build\m11-feedback-final --junitxml logs\m11-feedback-final.xml *> logs\m11-feedback-final.log; exit $LASTEXITCODE`.
- Deviations: none. Exact next action: collect focused gate and all tamper cases,
  run full regression, then a fresh cloud-disabled diagnostic with a 300s deadline.
  Future local-repair/reviewer attempts currently receive no review findings in
  worker context; inspect and test this local wiring if the new feedback trial
  confirms retry failure. Explicit image selection and full comparisons remain open.

### 2026-10-10 — M11 feedback regression and packaged checkpoint collected

- Focused gate 89925 completed with **238 passed / 3 failures**: the new settings
  digest used a model-only serializer on a plain dictionary. Replaced it with
  deterministic bounded JSON serialization. Affected benchmark tests reran:
  **29 passed/23.91s**, session 64826 collected exit 0,
  `logs/m11-deadline-fixed.{log,xml}`.
- Full regression 14948 collected exit 0: **817 passed, one known Windows
  symlink privilege skip/311.26s**. Command
  `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp build\m11-full-feedback --junitxml logs\m11-full-feedback.xml *> logs\m11-full-feedback.log; exit $LASTEXITCODE`.
  Scoped Ruff and compileall passed. No production source edits occurred after
  that full regression began. Later proposed image-selection tests are separate.
- Offline build passed:
  `$env:UV_CACHE_DIR='D:\003-Work\007-Agentic_Handler\build\uv-cache'; .tools\uv\bin\uv.exe build --wheel --offline --out-dir build\m11-wheel-feedback-2026-10-10 *> logs\m11-wheel-feedback-build.log; exit $LASTEXITCODE`.
  Wheel inspection passed:
  `.venv\Scripts\python.exe scripts\inspect_m11_wheel.py build\m11-wheel-feedback-2026-10-10\localforge-0.1.0.dev0-py3-none-any.whl *> logs\m11-wheel-feedback-inspection.log; exit $LASTEXITCODE`.
  Wheel SHA-256 `9bb543d883a522154de5ce37e50b12cb81fa8f3ee38a1822c11b9eef7b2c77af`.
  Packaged feedback method, loop limit, fixtures and isolated CLI/MCP/harness
  help verified. Still a development checkpoint, not V0.1 release acceptance.
- New-image source/runtime/request_hash/policy_hash tamper cases passed, each
  rejected with SandboxProtocolError and guest disappearance confirmed. Session
  73480 is still running remaining cases sequentially. No model/cloud process.
- Exact next action: collect the remaining tamper cases before adding explicit
  profile/image selection. Preserve legacy projects on their original base image;
  new selections must be recorded durably and bound to trial/final verification.
  Then refresh relevant validation and run a fresh short-deadline diagnostic.

### 2026-10-10 — M11 guest qualification complete and explicit image selection

- Collected sequential live tamper session **73480**, exit 0, all eight cases
  passed with protocol rejection and verified Sandbox disappearance. No guest or
  model process remained. Recomputed actual inventory hashes of both guest images;
  base and candidate unchanged. Combined qualification evidence
  `logs/m11-fastapi-qualification.json`, SHA-256
  `AA9F3F0544F4E42B548710DB4F2270BA8727F4AAB98A370A1AFB84FC736C89F5`.
  Inventory/evidence session 90168 collected exit 0; ten gates include security/API
  and resources plus the eight tamper cases. Prepared manifest stays immutable.
- Added explicit, default-off qualified FastAPI selection in LocalRuntimeFactory
  and harness `--enable-qualified-fastapi-runtime`. Only fixed qualified paths/
  hashes can be selected; no arbitrary directory/hash argument. New project policy
  records sandbox_runtime_hash before execution. Legacy unpinned projects use M6;
  new-image projects require opt-in on resume. Trial/final attestations bind the
  selected hash. Modified conductor/{runtime,control}.py and benchmarks/harness.py.
  Image-selection option participates in comparison settings provenance.
- Added tests/m11/test_runtime_environment.py. Red tests revealed the missing
  selection implementation; its temporary fixture initially tried changing an
  immutable project profile and was corrected to create a fresh project. No
  immutable-field rule was weakened. Expanded coverage: init selection, legacy
  compatibility, opt-in resume fence, manifest tamper, trial/final bindings,
  benchmark preflight/provenance and wrong-profile/unknown-hash rejection.
- Worker prompt v4 explicitly labels command output untrusted and directs failing
  checks toward a scoped repair. Output feedback marks output_is_untrusted=true;
  trust test confirms injected output stays in user data and out of system policy.
  **52 passed/2.22s**, logs `m11-feedback-trust.{log,xml}`. Previous 817-test full
  gate and feedback wheel predate these final prompt/image-selection changes.
- Runtime/control gate pending **71833**, command
  `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\m11\test_runtime_environment.py tests\m11\test_benchmarks.py tests\m10\test_runtime.py tests\m10\test_control.py --basetemp build\m11-env-fixed --junitxml logs\m11-env-fixed.xml *> logs\m11-env-fixed.log; exit $LASTEXITCODE`.
  Scoped Ruff/compileall passed. Wheel inspector now checks default-off image
  selection and the qualified new-image hash; current wheel refresh pending.
- Deviations: none. Exact next action: collect gate 71833, fix failures locally,
  launch full final regression and one fresh 300s cloud-disabled expense diagnostic
  (separate evidence, no performance recommendation). Refresh inspected wheel.
  Full successful matrix, actual cancellation/recovery measurements and reviewer
  repair-context wiring remain open; M11 is not complete.

### 2026-10-10 — M11 image selection verified; final validation running

- Runtime/control gate 71833 collected exit 0: **103 passed/108.74s**;
  `logs/m11-env-fixed.{log,xml}`. Explicit image choice, persistence compatibility,
  resume fences and trial/final bindings passed. All ten live new-image gates
  have passed; no qualification process remains.
- Full final regression pending **31306**:
  `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp build\m11-full-environment --junitxml logs\m11-full-environment.xml *> logs\m11-full-environment.log; exit $LASTEXITCODE`.
- Fresh cloud-disabled diagnostic pending **6541**:
  `.venv\Scripts\python.exe -m localforge.benchmarks.harness --root build\m11-feedback-diagnostic --assets-root . --project expense_cli --workers 1 --reviewer enabled --supervisor disabled --enable-qualified-fastapi-runtime --timeout-seconds 300 --max-trials 1 *> logs\m11-expense-feedback-diagnostic.log; exit $LASTEXITCODE`.
  Its 300s deadline triggers safe drain rather than process termination. No source
  edits while this trial runs. Concurrent unit tests/background load mean it is
  diagnostic evidence only, not a slot recommendation or timing comparison.
- Offline environment wheel build passed, log `m11-wheel-environment-build.log`,
  artifact `build/m11-wheel-environment-2026-10-10/localforge-0.1.0.dev0-py3-none-any.whl`.
  Inspection log `m11-wheel-environment-inspection.log`; collect result/hash.
- Exact next action: collect full regression, inspected wheel and bounded
  diagnostic; inspect safe failure/action evidence, confirm all owned processes
  drained and record the next local repair action. M11 remains in progress.

### 2026-10-10 — M11 final environment gate and short diagnostic collected

- Full gate **31306** collected exit 0: **826 passed, one known symlink privilege
  skip/313.79s**; `logs/m11-full-environment.{log,xml}`. Wheel inspection passed,
  `logs/m11-wheel-environment-inspection.log`, SHA-256
  `713defb34b839c1833c6c12dc307e9da0f7c521b2fe56772cecbda7943699a4a`.
  This checkpoint includes image selection and worker v4/output feedback.
- Diagnostic **6541** collected exit 1, journal blocked with benchmark_timeout
  after its 300s execution deadline and safe drain. Root
  `build/m11-feedback-diagnostic`; project `67bfd9db-0733-406a-9a0b-28ce9ec7c090`.
  Zero supervisor model_calls. No owned model/Sandbox/wsb process remained.
  Two tasks blocked, three pending; four failed attempts and one interrupted.
  Two real summary checks failed. No acceptance success or slot promotion.
- Safe audit evidence exposed a token-admission failure after an accepted storage
  patch: source/test bodies 1085/698 bytes, prior assistant action 2412 bytes,
  latest result 513 bytes; WorkerLimitError before inference on the next turn.
  The full latest patch unnecessarily competed with trusted context under the
  existing 2816-token input cap. Added a deterministic accepted-patch receipt in
  conductor/token_limits.py when exact tokenizer admission otherwise fails.
  It verifies typed patch arguments, successful tool result and current source
  hash; preserves policy/context/latest result/output caps, hashes the omitted
  original exchange, and keeps raw actions in private audit. Other malformed,
  failed, stale or still-oversized input fails closed. No context/model changes.
- Added tests/m11/test_patch_receipt.py. Initial fixture missed required duration_ms
  (6 failures), then strict Python validation rejected JSON lists/UUID strings
  (2 failures). Fixed fixture and used existing strict JSON validation correctly.
  Final **67 passed/6.12s**, `logs/m11-receipt-json.{log,xml}`; source/test Ruff pass.
- Deadline diagnostic also exposed persisted project status remaining RUNNING
  after its conductor drained. Harness now calls ControlService.close while the
  live conductor is still registered, so its existing transition path persists
  PAUSED. Added a simulated deadline/drain test using real state/control/Git but
  fake local work and no resource/cloud/guest calls; no simulated release result.
  Gate pending **28438**, command
  `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\m11\test_deadline_drain.py tests\m11\test_benchmarks.py tests\m10\test_control.py --basetemp build\m11-deadline-drain --junitxml logs\m11-deadline-drain.xml *> logs\m11-deadline-drain.log; exit $LASTEXITCODE`.
- Deviations: none. The 826-test/wheel checkpoint predates receipt/deadline fixes;
  refresh final regression/package after gate 28438. Use a new root for the next
  receipt diagnostic; old root is retained and its provenance has changed.
  Exact next action: collect deadline gate, full regression and one new bounded
  diagnostic; inspect actual token compaction/check feedback before comparisons.
  Reviewer findings/context wiring and successful full matrix remain open.

### 2026-10-10 — M11 receipt and deadline gates verified; final runs pending

- Corrected receipt validators to use strict JSON mode (lists/UUID strings remain
  valid JSON; no domain validation relaxed). Receipt gate passed **67 tests/6.12s**.
  Deadline/drain gate **28438** collected exit 0: **61 passed/51.13s**, including
  a real control/state/Git test that persists PAUSED after cancelling fake work.
- Full regression pending **10480**:
  `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp build\m11-full-receipt --junitxml logs\m11-full-receipt.xml *> logs\m11-full-receipt.log; exit $LASTEXITCODE`.
- Fresh receipt diagnostic pending **25033**:
  `.venv\Scripts\python.exe -m localforge.benchmarks.harness --root build\m11-receipt-diagnostic --assets-root . --project expense_cli --workers 1 --reviewer enabled --supervisor disabled --enable-qualified-fastapi-runtime --timeout-seconds 300 --max-trials 1 *> logs\m11-expense-receipt-diagnostic.log; exit $LASTEXITCODE`.
  Project `07586ea5-f684-43eb-85e7-71a79af4bf96`; code/settings are pinned. No
  production source edits during this trial. Safe events show history compaction
  and a real protected check, which failed generated-code acceptance; no success
  claimed. Keep this diagnostic separate from performance comparisons.
- Offline receipt wheel build/inspection passed, logs
  `m11-wheel-receipt-{build,inspection}.log`. Artifact
  `build/m11-wheel-receipt-2026-10-10/localforge-0.1.0.dev0-py3-none-any.whl`, SHA-256
  `ae3e36e84b210f1657bc882db94000a8a8a88f5c19b2785278b7f5394083233d`.
  Wheel inspector verifies the bounded receipt implementation as well as earlier
  MCP/fixtures/feedback/loop/image-selection behavior and isolated help commands.
  Scoped Ruff passed. Development artifact only; release gate stays false.
- Exact next action: collect 10480/25033, confirm safe drain/persisted PAUSED and
  no cloud/owned processes, summarize safe evidence and record the next local
  repair-context action. Remaining representative matrix and measured per-trial
  cancellation/recovery gates are unchanged. No architecture deviation.

### 2026-10-10 — M11 final collected checkpoint; no pending processes

- Final regression **10480** collected exit 0: **833 passed, one known Windows
  symlink privilege skip/324.51s**, `logs/m11-full-receipt.{log,xml}`. Final scoped
  Ruff and compileall passed after collection. Source remains uncommitted/untracked.
  Approved-plan SHA-256 remains
  `A45E8FFB31131B0F12606A233CECC54937E5C647011C96A0217896DEFB78E302`.
- Receipt diagnostic **25033** collected exit 1: journal blocked at benchmark_timeout,
  project **PAUSED/version 4**, five failed attempts/one interrupted; two tasks
  blocked/three pending, zero accepted tasks. Two protected storage checks failed
  generated code. Zero supervisor model_calls; model/Sandbox/wsb inventory empty.
  The real deadline now persists a resumable pause; no process was force-killed.
- Accepted-patch receipts reached real verification, proving the preceding patch
  admission failure was addressed. Safe audit metadata then identified a separate
  latest-check feedback failure: WorkerLimitError before inference with run_check
  fail results 1528/1522 bytes beside a 5657-byte trusted tool-schema prompt and
  source context 2328/2446 bytes. Safe evidence only (no prompts/code/output)
  `logs/m11-receipt-safe-evidence.json`. This result does not pass acceptance.
  Its implementation pin is
  `eaf7978c258da864dea68bc907ba6b28ce445effa25940aec5386c0bd338d5a6`;
  diagnostic settings pin
  `4c1a7052a12090e476fdfcedbd705e493098f72d653fdd2001f5edbd8055ef3e`.
- Current development wheel includes all final production fixes:
  `build/m11-wheel-receipt-2026-10-10/localforge-0.1.0.dev0-py3-none-any.whl`, SHA-256
  `ae3e36e84b210f1657bc882db94000a8a8a88f5c19b2785278b7f5394083233d`.
  Offline build, zip/module inspection, isolated CLI/MCP/harness help, frozen
  fixture counts, feedback/loop/image/receipt interfaces all passed. No release
  claim. New FastAPI image's ten live gates and explicit selection are complete.
- Pending processes: **none**. Do not repeat completed qualification gates or
  previous benchmark failures. Old blocked diagnostic roots bind old code/settings;
  retain them as evidence and use a new root after any code change.
- Exact next unfinished action: reread M11 acceptance; inspect agents/prompts.py
  worker_messages and conductor/token_limits.py using the safe evidence above.
  Reduce redundant full-machine-schema text in the trusted worker prompt with a
  compact deterministic guide derived from ToolRegistry; preserve exact broker/
  generation schemas, permissions, source bindings and the qualified 4096/2816/
  1024 limits. Add meaningful tests and use the pinned tokenizer to confirm a
  failed-check frame fits, then run a new cloud-disabled bounded diagnostic.
  This is a proposed ordinary implementation repair, not a context/model change.
  Next inspect conductor/service.py: previous-attempt items and reviewer repair
  findings are not wired into worker context, so retries still lack guidance.
  Wire and test that source-bound feedback before representative comparisons.
- Remaining M11 gates: successful full representative matrix/repetitions,
  per-trial cancellation/recovery measurements, release comparison/recommendation
  and final release package. Keep release_gate_passed false; no later milestone.
  Architecture deviations this turn: **none**. Cloud calls this turn: **zero**.

### 2026-10-10 — M11 compact worker tool guide verified

- Reread M11 requirements and V0.1 acceptance; M11 remains in progress.
- `agents/prompts.py` worker-v5 replaces redundant machine schema text with a
  deterministic registry-derived guide, including nested patch operations and
  defaults. System prompt is 2360 bytes (previously 5657). Exact generation and
  broker schemas, permissions, source context and qualified limits are unchanged.
- Added `tests/m11/test_worker_tool_guide.py` and tokenizer-only replay helper
  `scripts/check_m11_worker_frame.py`. Initial new assertions failed on existing
  schema_version and ContextBundle field assumptions; corrected tests.
- Command: `.venv\Scripts\python.exe -m pytest -q tests/m11/test_worker_tool_guide.py
  tests/m5 tests/m10/test_token_limits.py tests/m11/test_patch_receipt.py
  -p no:cacheprovider --basetemp build/m11-guide-tests-fixed
  --junitxml logs/m11-guide-tests-fixed.xml`; **66 passed**, 1.45s. Log sibling `.log`.
- Tokenizer command: `.venv\Scripts\python.exe scripts/check_m11_worker_frame.py
  --audit-root build/m11-receipt-diagnostic/expense_cli/w1-s1-r1-a0/r001/state/projects/07586ea5f68443eb85e771a79af4bf96/model-audits
  --state-root build/m11-guide-tokenizer`; exit0, `logs/m11-guide-tokenizer.log`.
  Both previously rejected failing-check frames now admit: 2668/1991 tokens within
  input2816/output1024/ctx4096. Original mandatory frames counted 2855/2837.
  Exact latest failure results and original context/bindings preserved; old whole
  exchange pairs omitted as required. No inference or cloud calls. Owned local
  tokenizer server stopped in finally; no pending process from these commands.
- Next: fresh bounded live diagnostic under a new root, then wire source-bound
  previous-attempt/reviewer findings into worker context. No architecture deviation.
- Pending live diagnostic: exec session **12377**, root `build/m11-guide-diagnostic`,
  log `logs/m11-guide-diagnostic.log`; standard harness command above, timeout300s,
  expense_cli/w1/reviewer enabled/supervisor disabled/FastAPI image opt-in. Collect
  exit and process drain before editing production sources. This is diagnostic
  evidence, not a representative performance comparison or release pass.

### 2026-10-10 — M11 live guide diagnostic collected; repair context wired

- Guide diagnostic session12377 collected exit1 (`benchmark_timeout`), root
  `build/m11-guide-diagnostic`, project03b2eaa1-d1b2-437f-8876-527d1e89541e.
  Three real checks failed; subsequent apply_patch/run_check actions and input
  compaction continued without WorkerLimitError. Zero accepted tasks; one attempt
  interrupted, five tasks pending, project PAUSED. Model/Sandbox/wsb inventory
  empty after drain. Safe evidence `logs/m11-guide-safe-evidence.json` (no raw
  messages/code/output). Executor pin
  `c64c3bb409b828a1fa8f1f0bb67ee21601adc594c109e32a86d6f4224b9eb1c5`;
  settings pin `4c1a7052a12090e476fdfcedbd705e493098f72d653fdd2001f5edbd8055ef3e`.
- Added conductor/feedback.py: strict bounded check/failure evidence, immutable
  checksummed records tied to attempt/task/base/input-manifest/fingerprint;
  legacy missing records explicitly unavailable. Previous failures now enter
  ContextProvider. REVIEW_REPAIR findings are hashed/bounded and rebuilt into the
  worker's context; source revision must match. Full findings remain private.
  Worker evidence grants no tools/checks/permissions/scope. Oversized repair
  feedback now fails explicitly before inference instead of silently omitting it.
- Verification-failure records retain the pinned check identity and artifact
  hashes, plus a 320-byte output tail. Worker summary uses a 120-byte tail and
  evidence hash; first review finding uses at most120 UTF-8 bytes. Exact source
  pins are verified from the full record before creating the context summary.
- Test fixture corrections: action helper keyword collision corrected; real
  integration exposed silent omission of the initial verbose reviewer summary.
  Compact summary and explicit admission check repaired that failure.
- Tests/commands: focused worker/budget66 passed (above); initial conductor suite
  48passed/1fixture failure; bounded-context9passed; final feedback/conductor/
  runtime/trust suite **68 passed**,75.15s, `logs/m11-feedback-context.{log,xml}`
  (session8440 collected exit0). Includes real state/Git + mocked provider/guest
  chain through two failed attempts, reviewer-guided third repair and integration;
  reduced-budget variant proves no inference when evidence is omitted. Eight
  negative/legacy cases verify checksum and original attempt/task/source pins.
- Strict record validation follow-up is `logs/m11-repair-record-typed.{log,xml}`;
  collect session40182. Scoped Ruff E4/E7/E9/F/I clean after import-only fixes.
  Wheel inspector extended to require compact guide and source-bound feedback.
- Architecture unchanged; cloud calls zero. Next: collect typed record tests,
  full regression and offline wheel, then fresh longer cloud-disabled diagnostic
  using a new root/source pin. Successful representative matrix and live per-trial
  cancellation/recovery measurements remain unfinished; release gate stays false.
- Strict record tests collected: session40182 exit0, **10passed**,14.86s. No
  inference/cloud/host generated-code execution; providers and guest mocked.
- Final full regression pending: session **91548**, command
  `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp build/m11-full-context
  --junitxml logs/m11-full-context.xml`, output `logs/m11-full-context.log`.
- Offline wheel build exit0: `UV_CACHE_DIR=build/uv-cache`,
  `.tools\uv\bin\uv.exe build --wheel --offline --out-dir build/m11-wheel-context-2026-10-10`;
  log `logs/m11-wheel-context-build.log`. Inspection command:
  `.venv\Scripts\python.exe scripts/inspect_m11_wheel.py
  build/m11-wheel-context-2026-10-10/localforge-0.1.0.dev0-py3-none-any.whl`;
  log `logs/m11-wheel-context-inspection.log`. Collect result before claiming pass.
- Scoped Ruff and compileall clean. Exact next action while session91548 runs:
  collect regression/package outcomes; fix any failures before fresh live diagnostic.
- Current implementation SHA-256:
  `9e5d1a212d897ae597c6b0f6985b0c7ed69f80e3314f04b2e38e99fdfe0457f2`.
  Approved plan SHA-256 unchanged. Offline inspection exit0; development wheel
  SHA-256 `090481f6efd80695fda106f42c0792ce19146523bbfdb35446c364393e728896`.
  This is a development artifact; full regression and live M11 acceptance remain
  pending. No pending build/inspection process; regression91548 still running.
- Full regression session91548 collected exit0: **845passed,1 known Windows
  symlink-privilege skip**,321.19s. XML/log `logs/m11-full-context.{xml,log}`.
  Covers state/scheduler/persistence/recovery/Git/verification/provider/escalation/
  budgets; all current repair-context tests included. No cloud calls.
- Next live command: `.venv\Scripts\python.exe -m localforge.benchmarks.harness
  --root build/m11-context-diagnostic --assets-root . --project expense_cli
  --workers 1 --reviewer enabled --supervisor disabled
  --enable-qualified-fastapi-runtime --timeout-seconds 600 --max-trials 1`;
  output `logs/m11-context-diagnostic.log`. New root/current source pin; no source
  edits until it drains. Timeout differs from earlier diagnostics and therefore
  intentionally creates a different settings pin. No performance/release claim.
- Live diagnostic pending: exec session **52599**. Collect with write_stdin;
  log `logs/m11-context-diagnostic.log`, root `build/m11-context-diagnostic`.
  Full regression/wheel/static validation have finished; only this diagnostic is
  pending. Last verified source pin9e5d1a212d897ae597c6b0f6985b0c7ed69f80e3314f04b2e38e99fdfe0457f2.
- Additional local review found a stale-message edge case: _fail writes feedback
  before the coordinator fences/rejects stale completion. New test
  `test_stale_failure_message_does_not_publish_repair_feedback` demonstrates the
  unwanted file write:1failed,2.28s, `logs/m11-stale-feedback-before.{log,xml}`.
  No DB mutation, inference or guest execution. The collected845pass suite
  predates this added regression. Do not call the current source final.
- Exact next action after session52599 drains: move save_failure_feedback after
  coordinator.complete returns ACCEPTED; optional missing feedback records remain
  explicitly unavailable across a crash between DB settlement and record write.
  Rerun stale + repair chain tests, full regression and rebuilt wheel inspection.
  Preserve the current diagnostic's original source pin and failure evidence.

### 2026-10-10 — M11 live repair path collected; context/fence follow-ups verified

- Session52599 collected exit1 (`benchmark_timeout`), project
  f09fda69-85ff-4fc3-b29a-a27bb4f28576, root `build/m11-context-diagnostic`.
  Six real checks failed, two attempts failed, review-repair interrupted; five
  tasks pending, zero accepted, project PAUSED; all model/Sandbox/wsb processes
  drained. Zero cloud calls. Safe evidence `logs/m11-context-safe-evidence.json`.
  Executor9e5d1a212d897ae597c6b0f6985b0c7ed69f80e3314f04b2e38e99fdfe0457f2;
  settingsa5c1388f4bba524d7c09ba59ae4b578e3256f434a0b1229a06f596a44879817c.
- Actual reviewer received one prior item, returned REPAIR, and the third worker
  received reviewer guidance in its user context. Initial attempt exhausted a
  local worker limit; local-repair failed before inference because its full
  failure summary exceeded remaining conservative context bytes. This is actual
  evidence of feedback admission, not a successful representative trial.
- Local follow-ups: failure feedback now publishes only after coordinator
  ACCEPTED, so stale completions have no file/state effects. Crash after DB
  settlement but before optional record leaves explicit legacy/unavailable evidence.
  Added deterministic fallback summaries (80/40/16-byte excerpts), preserving
  prior failure/check and first review finding plus hash of full feedback.
  Full source/check/review records remain unchanged. Every item must still fit;
  otherwise no inference starts. Existing context/token/output limits unchanged.
- Verification: stale-before test1failed proves bug; mistyped test path produced
  exit4/no tests, corrected to tests/m7. Fenced suite23passed22.92s, session60378
  collected0; final compact/fence/real repair-chain suite **24passed27.46s**,
  session36339 collected0, `logs/m11-compact-repair.{log,xml}`. Tight-budget case
  delivers both failure and reviewer guidance; insufficient-budget case fails
  closed. Scoped Ruff clean. One safe-metadata extraction failed on appended
  reviewer JSON, fixed parsing with raw_decode; no state/model effects.
- Current implementation pin:
  `20969e9c4ea102b44d117bb01b762f80a01db7297b1fc9b7c83ddc55ab2ddaf1`.
  Final full regression now runs: `logs/m11-full-context-fenced.{log,xml}`,
  basetemp `build/m11-full-context-fenced`. Current offline rebuild output
  `build/m11-wheel-context-fenced-2026-10-10`, logs
  `m11-wheel-context-fenced-{build,inspection}.log`.
- No architecture deviation. Exact next action: collect current regression,
  inspect current wheel, record hashes/processes; then fresh cloud-disabled live
  diagnostic to validate compact failure/reviewer guidance on the actual frozen
  task (do not resume the old code-pinned failed diagnostic). M11 release gate
  remains false; representative72matrix, per-trial live cancellation/recovery,
  comparison/recommendation and final release package are unfinished.
- Pending final regression exec session **6923**; collect before closing this
  checkpoint. Wheel build completed exit0; inspect current rebuilt wheel. Live
  sessions12377/52599 are collected and all owned model/guest processes drained.
- Final regression session6923 collected exit0: **847passed,1 known symlink
  privilege skip**,329.00s, `logs/m11-full-context-fenced.{log,xml}`.
  Scoped Ruff/compileall and rebuilt wheel inspection exit0. Current development
  wheel `build/m11-wheel-context-fenced-2026-10-10/localforge-0.1.0.dev0-py3-none-any.whl`,
  SHA256 `269bc9d7e8206adc9914658245e26162a2a425bc0dd76f30a22c0a0cbe8931ef`.
  A restricted-token attempt to read its protected build path was denied; rerun
  with the normal approved Windows token succeeded (no auto-review rejection).
- Fresh live validation command (after final regressions): standard cloud-disabled
  harness expense_cli/w1/reviewer enabled/FastAPI opt-in/timeout600/max-trials1,
  root `build/m11-compact-context-diagnostic`,
  log `logs/m11-compact-context-diagnostic.log`. Source20969e9c...; settingsa5c1388f...
  unchanged. Collect result and process drain; do not modify source during it.
- Fresh compact-context diagnostic pending exec session **34343**. Only this
  live diagnostic is pending; final tests/build/inspection are collected.

### 2026-10-10 — M11 compact retry live gate collected; production guidance repair

- Session34343 collected exit1 (`benchmark_timeout`), project
  265edf12-c51d-4692-9efb-0540cec91bd5, root `build/m11-compact-context-diagnostic`.
  Six checks failed; initial failed and local-repair interrupted; five pending,
  zero accepted; PAUSED; all owned processes drained. No cloud calls.
  Safe evidence `logs/m11-compact-context-safe-evidence.json`.
- Compact prior feedback **reached live local-repair inference and checks**, user
  context2632bytes, one source-bound compact prior item. The preceding byte-budget
  failure is repaired. Actual remaining failure: ModuleNotFoundError for `src`.
  All completed patches (five) touched tests/test_amounts.py; neither attempt
  created production src/expense/amounts.py. Read-only AST/path inspection (no
  generated-code execution) confirmed protected imports and scope agree: tests
  import src.expense.amounts and task authorizes that exact source module.
  This is worker behavior, not a frozen-contract/architecture contradiction.
- Worker-v6 adds generic source/acceptance-test inspection, production-code and
  missing-module guidance. No benchmark solution or hardcoded source implementation;
  permissions, typed schemas, broker and qualified context/output caps unchanged.
  Existing tool-guide test and wheel inspector updated for v6. No architecture
  deviation. New code requires a new diagnostic root, preserving earlier failures.
- Final full847pass/1skip run was **before this prompt-only change**; retain its
  source pin20969e9c... and logs. Current targeted worker/M11/token-budget suite
  pending exec **42516**, `logs/m11-production-guide.{log,xml}`, basetemp
  build/m11-production-guide. Current pinned-tokenizer replay collected exit0,
  `logs/m11-production-guide-tokenizer.log`, no inference/cloud calls; owned
  tokenizer server stopped. Collect exact counts and targeted outcome next.
- Current prompt-only validation collected: **229passed75.64s**, session42516
  exit0; all worker/M11/token-limit tests pass. Prior full847pass/1skip remains
  associated with pre-v6 source. Pinned tokenizer admits saved failed-check frames
  at2710/2033 tokens within2816, output1024 unchanged; system2605bytes. Zero
  inference/cloud calls for replay. Scoped Ruff clean.
- Current source SHA256:
  `3c2775767184b6ed662938c5975f7fd1e516b47c5dd7be4287321e2691af52e4`.
  Offline v6 wheel build/inspection exit0,
  `build/m11-wheel-production-guide-2026-10-10/localforge-0.1.0.dev0-py3-none-any.whl`,
  SHA256 `298a3483156016e652121ab339654303e6a2aa7eb4ee8e1105398746eae79387`.
  Logs `m11-wheel-production-guide-{build,inspection}.log`.
- Fresh v6 live diagnostic now running: standard cloud-disabled expense_cli/w1/
  reviewer enabled/FastAPI opt-in/timeout600/max-trials1 command, root
  `build/m11-production-guide-diagnostic`, log `logs/m11-production-guide-diagnostic.log`.
  Collect pending session and process drain before edits. Acceptance observation:
  verify source/test reads and creation of actual src/expense/amounts.py, then
  protected checks/integration; do not count test-only patches as a successful task.
- Longer v6 root exited9.57s, before attempts/inference, `execution_failed`;
  log `m11-production-guide-diagnostic.log`. Server loaded/listened, no CUDA OOM
  or port-conflict log evidence; cause unconfirmed. Project retained RUNNING despite
  drained/absent owned processes; preserve this recovery/cleanup issue. Safe
  `logs/m11-v6-setup-safe-evidence.json`, project06645bb2-ec8f-492e-a394-ec2e4cbb27f6.
- Retried same v6 code/settings in shorter root **build/m11-v6**, pending exec
  **22036**, log `logs/m11-v6-diagnostic.log`. Worker actually started, unlike
  the longer-root setup failure. This does not prove the cause was path length.
  No architecture change/source edit/credential read/unrelated process termination.
  Collect this session before further production changes; project
  e4a55f66-59ac-44ba-a5c7-1c2d7b6eb2eb.

### 2026-10-11 — M11 deterministic prerequisite inspection

- Reread M11 requirements and acceptance criteria. M11 remains in_progress;
  representative live acceptance, matrix comparisons, per-trial cancellation/
  recovery and final release gate are still unfinished. M0–M10 remain complete.
- Collected v6 exec22036 exit1: benchmark_timeout, PAUSED, five pending tasks,
  zero accepted tasks; initial/local repair failed and review repair interrupted.
  Model audit confirms no source/test reads. Two completed test-file patches and
  two run_check protocol actions; no persisted verification runs in this root.
  Safe evidence logs/m11-v6-safe-evidence.json. Owned model/Sandbox process
  inventory empty. No cloud calls. Earlier inferred source creation is not proof
  of an accepted production patch; retained audit evidence is authoritative.
- Ordinary implementation repair, no architecture deviation: conductor derives
  prerequisite inspection paths from existing pinned files explicitly named in
  trusted pytest argv; worker-v7 narrows the existing broker schema to bounded
  prefix reads and rejects bypasses before effects. Failed reads keep the gate
  closed; after success the original tools/permissions are restored.
- src/localforge/agents/{worker,prompts}.py, conductor/service.py and
  tools/executor.py modified. read_file now verifies the full pinned file (1 MiB
  ceiling) before bounding the returned excerpt; previous response-size limit
  erroneously rejected larger files before line/excerpt selection. No new tools,
  dependencies, cloud calls or frozen benchmark changes.
- Added tests/m11/test_required_inspection.py for sequencing, malicious provider
  bypass, failed/stale reads, multi-file inspection, bounded failures, missing
  source, full-file hash/excerpt behavior and trusted argv selection. Additional
  actual conductor/Git/fake guest integration case added after first run.
- First validation: .venv/Scripts/python.exe -m pytest
  tests/m11/test_required_inspection.py tests/m4 tests/m5
  tests/m11/test_repair_context.py -q --basetemp build/m11-inspection-tests
  --junitxml logs/m11-inspection-tests.xml, redirected to matching .log.
  Exec9626 collected exit0: 134passed25.92s (before final integration case).
  Scoped Ruff E4,E7,E9,F,I passed after import sorting. Approved plan SHA unchanged.
- Next action: run complete regressions including actual conductor integration,
  build/inspect fresh v7 wheel, then run a fresh short-root cloud-disabled live
  diagnostic. Do not reuse completed failed roots or compare mixed source pins.
  Longer-root setup failure with orphaned RUNNING state remains recorded/open.

- Final inspection integration suite collected exit0: **15passed4.22s**,
  logs/m11-inspection-chain.{log,xml}. First approval review timed out before
  execution; one permitted retry succeeded. Full regression/build/inspection
  review timeouts likewise occurred before starting; permitted separate retries
  succeeded. No safety objection or unresolved approval requirement.
- Full current v7 regression exec82332 collected exit0: **862passed1knownskip**,
  332.20s, logs/m11-regression-v7.{log,xml}. Command .venv/Scripts/python.exe -m
  pytest -q --basetemp build/m11-regression-v7 --junitxml
  logs/m11-regression-v7.xml, redirected to matching .log. Scoped Ruff and
  compileall pass. Source SHA8be0d4eebfb03a00f828442a74c8b599ace36929860af300c7851c8259cbdfb6.
- Offline wheel command: UV_CACHE_DIR=workspace/build/uv-cache,
  .tools/uv/bin/uv.exe build --wheel --offline --out-dir
  build/m11-wheel-v7-2026-10-11; exit0. Wheel
  localforge-0.1.0.dev0-py3-none-any.whl SHA
  3abc126ef70d8f29fde2d133ace1ef05bdbde4692c61e0506bda84bc1b5bc836.
  scripts/inspect_m11_wheel.py against this wheel exit0; logs
  m11-wheel-v7-{build,inspection}.log. No dependency changes.
- Fresh live command: .venv/Scripts/python.exe -m localforge.benchmarks.harness
  --root build/m11-v7 --assets-root . --project expense_cli --workers 1
  --reviewer enabled --supervisor disabled --enable-qualified-fastapi-runtime
  --timeout-seconds 600 --max-trials 1; log logs/m11-v7-diagnostic.log.
  Pending exec **57480**. Collect required read/patch/check evidence and process
  drain before further source edits. All other test/build commands collected.

### 2026-10-11 — M11 v7 diagnostic collected and failure repair underway

- Exec session 57480 was no longer attachable after the prior chat stopped, but
  the persisted trial log and record show it completed at 01:02:50 local with
  `benchmark_timeout`. `build/m11-v7/summary.json` reports zero completed of
  72, one blocked and 71 pending; release gate false. Project
  `0e871c95-db94-47d1-98d5-d66b12250013` is PAUSED; the owner records are
  released, original owner PID 39424 is absent, and the local process inventory
  has no Python, pytest or llama server. No cloud call was enabled.
- Safe aggregate evidence is `logs/m11-v7-safe-evidence.json`. Six worker
  attempts read their required protected test files. Four patches were accepted:
  three test files and `src/expense/storage.py`. The storage check passed, but
  the worker omitted its changed test file from its completion declaration, so
  the conductor correctly rejected that attempt. Other attempts looped on empty
  `git_diff` responses or repeated out-of-scope test-file patches. No production
  amount or summary implementation was accepted. No benchmark task was accepted.
- The longer-root v6 failure occurred during attempt workspace materialization,
  before worker inference. Path length is a hypothesis, not confirmed. The
  separate confirmed recovery issue is that a background operation failure left
  the project RUNNING after the job had drained. Focused fixes for worker
  sequencing and this durable state transition are underway; failed roots and
  private audit artifacts are preserved.
- Created `docs/security.md` and a clearly non-release
  `docs/release-v0.1.md` draft. Both distinguish collected qualification from
  pending live matrix, cancellation/recovery and final package gates. The v7
  regression and development wheel remain evidence for v7 only; subsequent
  source changes require fresh validation and a new live root.

### 2026-10-11 17:06 +05 — M11 v11 integration repair and lint-clean fixture gate

- Status: M11 remains `in_progress`; no representative repetition has yet been
  accepted. M0–M10 remain complete. No Git commit or cloud call was made.
- v8 introduced broker-derived completion paths and moved protected-import
  inspection into the conductor. Its full regression was 872 passed, one known
  symlink privilege skip; its 600-second local diagnostic timed out with zero
  accepted tasks. Evidence: `logs/m11-regression-v8.{log,xml}` and
  `logs/m11-v8-diagnostic.log`.
- v9 rejected created Python modules that import themselves and clarified that
  protected tests are contracts, not source to copy. Its full regression was
  873 passed, one known skip; offline wheel build/inspection passed. Its local
  diagnostic reached a candidate that passed `task.export`, then trial
  integration failed Ruff. `logs/m11-v9-diagnostic.log` and
  `build/m11-v9/summary.json` report zero accepted repetitions. The rejected
  intent left the integration ref at the initial SHA, but the conductor treated
  the rejection as fatal and paused the project. Process audit found no
  Python, llama, pytest or Sandbox runner after the run.
- v11 repair: `Conductor.run_one` now catches only a durable rejected
  integration verification with an unchanged ref and matching candidate,
  marks the passed candidate attempt with `FailureClass.INTEGRATION`, and saves
  source-bound bounded trial check feedback. The scheduler can then claim a
  local repair. Repository divergence and non-rejected errors still propagate.
  Added focused integration/retry coverage and updated the protected-trial test.
- The v9 trial's Ruff output proved the frozen `validation/` contracts had
  unsorted imports before any worker edit. The fixture builder now applies only
  Ruff import sorting, rechecks all seed files, and explicitly refreezes all
  three project manifests and canonical task IDs. New package manifest hashes:
  `expense_cli` 8c2ee68fef8b5e24b036718fc1c98736234adc844c47f2fd3f71baf2bf087dab;
  `url_shortener` b8e054eb5355f25620cce6f72a4c88e94cedb4bbb1c012fca0fbf5b44775084b;
  `job_service` 98e0c3f6a680eebe69231c403b2329e1fb2103076fb018278dade06719a40fdb.
  All three extracted seed trees pass pinned Ruff. No old diagnostic root is
  eligible for comparison against this fixture pin.
- Full v11 regression command: `.venv/Scripts/python.exe -m pytest -q -p
  no:cacheprovider tests --basetemp build/m11-regression-v11 --junitxml
  logs/m11-regression-v11.xml`; exit 0, 874 passed, one known Windows symlink
  privilege skip in 332.31 seconds. Log `logs/m11-regression-v11.log`.
  Scoped Ruff and conductor compileall passed. Benchmark implementation hash:
  436899dedd91305215a1e6b75c962464f0f6615b9ddb047209266aa83cfd4d22.
- Offline v11 wheel build and inspection both exit 0. Wheel:
  `build/m11-wheel-v11-qualified/localforge-0.1.0.dev0-py3-none-any.whl`,
  SHA-256 27c360f376a13a2f58de1bd77789ad89acea663c7b4571bdd63e24bf9d34886a.
  Evidence: `logs/m11-wheel-v11-{build,inspection}.log`. No dependency changes.
- Pending process: fresh local `expense_cli` diagnostic launched with
  `.venv/Scripts/python.exe -m localforge.benchmarks.harness --root
  build/m11-v11 --assets-root . --project expense_cli --workers 1 --reviewer
  enabled --supervisor disabled --enable-qualified-fastapi-runtime
  --timeout-seconds 900 --max-trials 1`; log `logs/m11-v11-diagnostic.log`.
  Exact next action: collect this run, audit process drain and state/ref,
  then continue toward a successful frozen repetition. The 72-trial matrix,
  cancellation/recovery measurements and final release gate remain open.

### 2026-10-14 — M11 v11 result, trial replay and v12 diagnostic

- Collected `build/m11-v11/summary.json` and
  `logs/m11-v11-diagnostic.log`: the single cloud-disabled `expense_cli`
  repetition timed out after 900 seconds; 0 of 72 matrix trials complete,
  one blocked, 71 pending, release gate false. Project is PAUSED and the
  integration ref remains its initial SHA. Three tasks were blocked by local
  worker limits; two export candidates reached durable rejected integration
  intents. Each rejection kept the ref unchanged and recorded an integration
  failure on its passed attempt; the scheduler started a bounded local repair.
  A post-run process audit found no Python, llama, pytest or Sandbox process.
- The first export trial's Sandbox mailbox had passing compileall, pytest,
  Ruff and `task.export` commands, but no verification-completed event or
  bounded check feedback was produced. A direct model-free replay of that
  rejected trial commit using the qualified Windows Sandbox completed all four
  checks and returned a passing verifier result. Replay evidence:
  `logs/m11-v11-trial-probe.log`; its separate scratch state is
  `build/m11-v11-trial-probe`. The original host-side exception was not
  persisted, so a transient Sandbox/observer failure remains a hypothesis,
  not a confirmed root cause.
- v12 source changes: copied acceptance tests rejected as self-importing
  production modules now receive a specific, safe broker error message.
  Rejected integration attempts also retain the exception class, without raw
  host paths, in source-bound failure feedback. Focused tests passed. Full
  regression: `logs/m11-regression-v12.{log,xml}`, 874 passed, one known Windows
  symlink privilege skip, exit 0 in 338.77 seconds. Scoped Ruff import checks
  and compileall passed. Benchmark implementation SHA-256:
  6ef7daa4a668d07da880726af381f7a92e723806f41c823f69992d4a8526806d.
- Offline v12 wheel build and inspection passed. Wheel:
  `build/m11-wheel-v12-qualified/localforge-0.1.0.dev0-py3-none-any.whl`,
  SHA-256 7a28a8b5fc5479350637cc26fa4a613e983375f7b02013ebf98fcd4e033bca1a;
  logs `m11-wheel-v12-{build,inspection}.log`. No dependency changes.
- Pending process: one fresh cloud-disabled local diagnostic under
  `build/m11-v12`, command `.venv/Scripts/python.exe -m
  localforge.benchmarks.harness --root build/m11-v12 --assets-root .
  --project expense_cli --workers 1 --reviewer enabled --supervisor disabled
  --enable-qualified-fastapi-runtime --timeout-seconds 900 --max-trials 1`,
  log `logs/m11-v12-diagnostic.log`. Exact next action: collect its summary,
  inspect safe failure feedback and trial checks, audit process drain, then
  decide the smallest source repair. The representative matrix,
  cancellation/recovery measurements and final V0.1 release gate remain open.

### 2026-10-14 — M11 v12 Sandbox failure and v13 reporting repair

- The cloud-disabled v12 `expense_cli` diagnostic ended at its 900-second bound:
  `build/m11-v12/summary.json` has zero completed trials, one blocked and 71
  pending. Its nine Windows Sandbox guest runner commands each returned guest
  `ExitCode: 1`; the subsequent exporter commands were blocked by Windows
  Application Control (`0x800711C7`). All nine durable Sandbox ownership records
  say `stopped`; the qualified CLI inventory was empty after the run. The worker
  had moved past the self-import guard and submitted accepted patches, but no
  task reached accepted trial integration. The live failure is environmental;
  the exact guest exception is not available through the CLI.
- A model-free v13 replay of the previously passing v11 rejected trial commit
  returned the same guest exit code 1 and stopped cleanly before exporter or
  host output sharing. Evidence: `logs/m11-v13-trial-probe.log` and
  `build/m11-v13-trial-probe`. This isolates the current failure from the
  worker's generated patch; it does not identify the guest failure's cause.
- v13 fixes the reporting path: the Windows adapter checks the guest exit code
  and stops before export on failure. The broker exposes a safe
  `sandbox_unavailable` error, and the worker/conductor classify that as an
  environment failure rather than spending repair attempts on code. Focused
  tests: 45 passed. Full regression: `logs/m11-regression-v13.{log,xml}`,
  878 passed, one known Windows symlink privilege skip, exit 0 in 335.66
  seconds. Scoped Ruff import checks and compileall passed. Benchmark
  implementation SHA-256:
  3727858807bfc267d9275666e02543d0c7dc11e7010584ba221b204d951ff52a.
- Offline v13 wheel build and inspection passed. Wheel:
  `build/m11-wheel-v13-qualified/localforge-0.1.0.dev0-py3-none-any.whl`,
  SHA-256 17ee07de5774d36d84aa6553f452b7d2c53c05cfe0647967820f7bad0c35d0c4;
  evidence `logs/m11-wheel-v13-{build,inspection}.log`. No dependency changes.
  The full 72-trial matrix, cancellation/recovery measurements and V0.1 release
  gate remain open until the Windows Sandbox guest failure is resolved.

### 2026-10-18 — M11 resume and guest failure diagnosis

- Status: M11 remains in_progress. Read approved M11 definition of done,
  implementation handoff and newest v13 progress. Previous v13 full regression
  and wheel evidence retained; no model/cloud call or benchmark root reused.
- Process audit: qualified wsb inventory empty; only the idle WindowsSandboxServer
  service is present. No Python, llama or guest runner process is pending.
  Sandboxed CLI inventory/CIM calls could not access local IPC; authorized
  unsandboxed read-only audit succeeded with exit 0.
- Planned diagnostic: build/m11-sandbox-diagnostic.py wraps the existing fixed
  M6 smoke runner with guest-local stderr capture, then copies diagnostics only
  after the runner exits to a separate diagnostic directory. Existing pins,
  network isolation, mailbox validation and owned-instance teardown remain.
  Diagnostic text is not accepted as a verifier result. No architecture change.
- Exact next action: run this model-free probe against a fresh state root,
  inspect bounded stderr and CLI evidence, then repair only a confirmed cause.

- Model-free stderr-capture probe completed exit 0 (exec51808), using
  `.venv/Scripts/python.exe build/m11-sandbox-diagnostic.py --runtime-root
  build/m6-runtime --state-root build/m11-guest-diag-20261018`, log
  `logs/m11-guest-diag-20261018.log`. Run
  `6cd2c680-ba11-4a80-8f87-11f631509ec5` passed compileall, pytest and Ruff;
  its separate runner.log was empty, result mailbox passed validation, and
  teardown inventory was empty. This does not establish the prior root cause.
- Initial replay command used an incorrect historical trial-state path and
  failed before inference/Sandbox with sqlite3.OperationalError (exit 1), log
  `logs/m11-direct-probe-20261018.log`. It only created an empty fresh probe root.
  Located the actual retained state; corrected replay is running as exec69604:
  `.venv/Scripts/python.exe build/m11-trial-probe.py
  build/m11-v11/expense_cli/w1-s1-r1-a0/r001/state
  build/m11-direct-probe-20261018b .`, log
  `logs/m11-direct-probe-20261018b.log`. This uses the unmodified standard
  adapter, retained trial commit and original pinned runtime/runner.
- Refreshed stale current milestone/next-action headers in progress.md;
  historical entries remain intact. Production source is unchanged.
  implementation.md has a pre-existing invalid UTF-8 byte and needs a minimal
  byte-preserving handoff insertion. Exact next action: collect exec69604.

- Standard-adapter replay exec69604 completed exit 0. Run
  `90158100-48a9-43ce-85b0-16fede5aacd3` passed compileall, pytest, Ruff
  and task.export, validated the hash-bound result and stopped its instance.
  Evidence: logs/m11-direct-probe-20261018b.log and its sandbox-runs CLI,
  ownership and result mailbox. The prior guest failure does not reproduce
  today; no confirmed cause or source fix is claimed.
- Current implementation SHA-256 remains the qualified v13 pin:
  3727858807bfc267d9275666e02543d0c7dc11e7010584ba221b204d951ff52a.
  Runner and approved-plan pins match their recorded values. The sandboxed
  wheel-file hash read was denied; existing recorded wheel evidence retained.
- Fresh bounded local diagnostic exec14788 is running:
  `.venv/Scripts/python.exe -m localforge.benchmarks.harness --root
  build/m11-v13-live-20261018 --assets-root . --project expense_cli
  --workers 1 --reviewer enabled --supervisor disabled
  --enable-qualified-fastapi-runtime --timeout-seconds 1800 --max-trials 1`;
  log logs/m11-v13-live-20261018.log. No production source change while it runs.
  Exact next action: collect the trial result, inspect accepted contracts and
  failure classes, audit process drain, then choose any evidence-backed repair.
- Inserted the latest implementation.md handoff using byte-preserving editing;
  its pre-existing invalid UTF-8 byte and all historical content are preserved.

- During the unchanged v13 live run, the initial money task and local repair
  repeated byte-identical apply_patch updates and reran failed checks; the
  reviewer returned repair with no findings, then its worker failed protocol.
  The task is blocked; the independent storage task is still running. All
  collected guest results are valid implementation failures, not startup errors.
- Confirmed a broker issue with a new regression file
  tests/m11/test_noop_patch.py (test-only edit; v13 implementation hash unchanged).
  Entirely unchanged update batches currently return ok=True and perform file
  replacements, which can masquerade as repair progress. A mixed batch with an
  actual edit should continue to work. Planned minimal repair: reject only an
  entirely unchanged batch after scope/preimage validation and before mutation,
  with a static safe error. No architecture, benchmark contract or limit change.
- Initial sandboxed pytest could not create/read its temporary fixture root
  (PermissionError; exit 1, logs/m11-noop-red-20261018.log). Unsandboxed trusted
  focused rerun exit 1 confirmed the intended red tests: 2 failed, 1 passed,
  0.54 seconds, logs/m11-noop-red-20261018b.{log,xml}. Test command:
  .venv/Scripts/python.exe -m pytest -q -p no:cacheprovider
  tests/m11/test_noop_patch.py --basetemp build/m11-noop-red-20261018b
  --junitxml logs/m11-noop-red-20261018b.xml, redirected to matching .log.
- Exact next action: collect/drain exec14788 before modifying production source;
  then implement the narrow no-change guard and run focused/full qualification.

- New confirmed integration blocker: storage passed its worker contract and
  conductor verification, but integration trial c9fec633-69ee-43f1-acbe-c515915af58a
  was rejected with RuntimeError. Both runner/exporter CLI commands exited 0,
  the instance stopped, and no verification_completed event followed. This is
  distinct from the historical guest exit-code failure.
- Root cause reproduced without models or Sandbox: CancellationToken owns one
  asyncio.Event, bound during worker checks on the conductor loop. trial_verify
  reuses that token inside asyncio.run on the integration thread. cancel.wait()
  then raises RuntimeError: Event is bound to a different event loop; the
  Sandbox adapter can discard the successful result while draining that waiter.
  tests/m11/test_trial_cancellation.py reproduces this sequencing; first focused
  red run exit 1 (1 failed in 0.38s), log
  logs/m11-trial-cancellation-red-20261018.log.
- Planned priority repair after exec14788 drains: keep the same one-way token
  interface, protect first cancellation reason with a thread lock, and register
  per-loop futures notified with call_soon_threadsafe. Cancelled waiters must
  unregister; cancellation must wake worker and trial loops without polling or
  long-lived executor threads. Add cross-thread wakeup and successful adapter
  result regressions. Ordinary implementation repair, no architecture change.
  The no-change patch guard remains the second narrow repair in this revision.

### 2026-10-18 — M11 v14 cancellation and unchanged-patch repairs qualified

- Live v13 exec14788 collected exit 1: benchmark_timeout; project PAUSED,
  zero integrated tasks, one blocked money task and four pending tasks. Eighteen
  Sandbox ownership records stopped; sixteen host verification events contain
  twelve failed and four passing task/conductor results. Both integration
  trials exported results but their cancellation waiters raised RuntimeError.
  Trial mailboxes also contain actual Ruff failures (generated source import
  order and the immutable storage contract). No acceptance or release success.
- Process audit after collection: wsb inventory empty, no Python, llama or guest
  runner; only idle WindowsSandboxServer. Safe aggregate evidence:
  logs/m11-v13-live-20261018-safe-evidence.json. Failed roots remain intact.
- Modified models/protocol.py: CancellationToken keeps its public one-way API,
  serializes the first reason under a thread lock, registers per-loop futures,
  notifies via call_soon_threadsafe and unregisters cancelled waiters. No polling
  or persistent executor wait threads. This repairs real integration-loop reuse.
- Modified errors.py, tools/patches.py and tools/executor.py: wholly unchanged
  update batches fail after scope/preimage checks and before filesystem writes,
  with a fixed safe error. Mixed batches with real edits remain valid.
- New tests/m11/test_trial_cancellation.py and test_noop_patch.py cover cross-loop
  reuse, cross-thread cancellation, retained successful adapter output, first
  reason preservation, no-write unchanged rejection and mixed real edits.
  Initial all-red cancellation test with debug-mode cleanup hung on the old
  non-thread-safe event; only its verified two pytest Python PIDs were stopped.
  Bounded final reproduction: 3 failed in 0.57s, exit 1,
  logs/m11-trial-cancellation-red-final-20261018.{log,xml}.
- Focused trusted suite (new tests + M4/M5/M6): 137 passed in 5.99s, exit 0,
  logs/m11-v14-focused-20261018.{log,xml}. Scoped Ruff E4,E7,E9,F,I and compileall
  passed. Full v14 regression exec87353 exit 0: 884 passed, one known symlink
  privilege skip in 357.61s; logs/m11-regression-v14-20261018.{log,xml}.
  Implementation SHA b72727dca1176b8421e4c75aa254625201a7358d5fa768f3581c518cf26ef76c.
  Offline v14 wheel build and isolated inspection passed; evidence
  logs/m11-wheel-v14-20261018-{build,inspection}.log. No dependencies/cloud calls.
- Additional concrete fixture defect: protected import grouping changes when
  formerly absent src modules appear. Pinned Ruff static regression reproduces
  this on all three projects (3 failed in 0.56s),
  logs/m11-fixture-lint-red-20261018.{log,xml}. Empty trusted placeholder modules
  suffice; no benchmark implementation or test code was executed on the host.
- Next v15 repair: embed protected .ruff.toml with src known-first-party before
  freezing; rerun import-only formatting and explicitly repin fixture manifests
  and any affected canonical contract IDs. Verify all contract ASTs unchanged.
  This fixes an impossible protected-style requirement without relaxing checks
  or changing acceptance assertions. Original fixtures/catalog/builder retained
  at build/m11-fixture-preimage-20261018. Architecture unchanged.
- Exact next action: apply this fixture-only correction, run focused/full v15
  checks and refresh package, then run a real shared-token threaded trial replay
  and a fresh cloud-disabled diagnostic. No pending process at this checkpoint.

### 2026-10-18 — M11 v15 fixture classification correction

- Added protected .ruff.toml (lint.isort.known-first-party=[src]) to the freeze
  builder, then explicitly ran scripts/freeze_m11_benchmarks.py --refreeze-lint
  (exit 0, logs/m11-fixture-refreeze-20261018.log). Repinned catalog.py.
- Verified AST equality for every protected Python contract, unchanged task
  plans/objectives and unchanged non-Python seed content; .ruff.toml is the sole
  added seed file. Evidence logs/m11-fixture-refreeze-20261018.json. Canonical
  IDs changed only where import formatting changed (2 expense, 8 URL, 9 jobs).
  No test assertion, check requirement, model context/slot setting or dependency
  was changed. Fresh comparisons must use these fixture pins; old failures stay.
- New packaged manifest SHA-256 pins:
  expense_cli 8eac94ebdc9c4bd5354f8f6725d5779f654f2b1a1967bdb528b8070dffefbb91;
  url_shortener 79ddc11154999c9ca41a8f47ab4ea2627270bff38a57b80e543919e6ec9dd812;
  job_service 2daeb825ab64c9008a7345105d2ea577005a610c6a0579684bafcaf821333756.
- v15 implementation SHA-256:
  96760e129972e5d10ec00d1f333215dbba6403b10172b9bacb999779a8c2b60c.
  Scoped builder/catalog/new-test Ruff and compileall pass. Current focused
  validation exec85689 is running: .venv/Scripts/python.exe -m pytest -q
  -p no:cacheprovider tests/m11 tests/m4 tests/m5 tests/m6 --basetemp
  build/m11-v15-focused-20261018 --junitxml logs/m11-v15-focused-20261018.xml,
  redirected to matching .log. No live/model/Sandbox process is pending.
- Prepared model-free replay helper build/m11-threaded-trial-probe.py. It binds
  and drains a waiter on the worker loop, then runs the retained v11 known-good
  trial verifier on a thread's asyncio.run using the SAME cancellation token.
  Run only after v15 tests pass, with a fresh scratch root; no old state reset.
- Exact next action: collect exec85689, complete full v15 regression and offline
  wheel inspection, then shared-token live replay and fresh local diagnostic.

- Collected focused exec85689 exit 0: 336 passed in 91.18s. Asyncio debug-mode
  cancellation regressions also passed (3 in 0.25s, exit 0), log
  logs/m11-trial-cancellation-debug-20261018.log. Offline v15 wheel build and
  isolated inspection exit 0, logs/m11-wheel-v15-20261018-{build,inspection}.log.
  Runtime-only review patch saved at logs/m11-runtime-repairs-20261018.patch.
- Final full v15 regression is running; command .venv/Scripts/python.exe -m
  pytest -q -p no:cacheprovider tests --basetemp build/m11-regression-v15-20261018
  --junitxml logs/m11-regression-v15-20261018.xml, redirected to matching .log.
  Exact next action: collect this full regression before live shared-token replay.

- Final v15 full regression exec88387 collected exit 0: 887 passed, one known
  Windows symlink privilege skip in 337.77s; logs/m11-regression-v15-20261018.{log,xml}.
  Source SHA remains 96760e129972e5d10ec00d1f333215dbba6403b10172b9bacb999779a8c2b60c.
  Wheel build/isolated inspection passed; wheel SHA-256
  a3421290e7aeb225bd5b9501ee7717b36677a81483067fbc893314e444c57cb2.
  Scoped lint/compile checks passed. No dependency or architectural change.
- Live shared-token threaded replay launched with .venv/Scripts/python.exe
  build/m11-threaded-trial-probe.py
  build/m11-v11/expense_cli/w1-s1-r1-a0/r001/state
  build/m11-threaded-probe-v15-20261018 .; redirected to
  logs/m11-threaded-probe-v15-20261018.log. Collect its session/result and
  teardown before a fresh model benchmark. No cloud calls.

- Real shared-token replay exec96386 collected exit 0: compileall, pytest, Ruff
  and task.export all passed on the integration thread after the same token had
  a waiter on the worker loop. Logs/m11-threaded-probe-v15-20261018.log and
  build/m11-threaded-probe-v15-20261018 retain CLI, ownership and mailbox evidence.
  Exporter exited 0; stop/inventory proves teardown. This validates the actual
  cross-loop adapter path repaired in v14, using final v15 source.
- Fresh representative repetition launched with final v15/fixture pins and the
  approved full deadline: .venv/Scripts/python.exe -m
  localforge.benchmarks.harness --root build/m11-v15-live-20261018 --assets-root .
  --project expense_cli --workers 1 --reviewer enabled --supervisor disabled
  --enable-qualified-fastapi-runtime --timeout-seconds 7200 --max-trials 1;
  redirected to logs/m11-v15-live-20261018.log. One model/decoding slot and one
  Sandbox slot remain; no cloud call. Do not edit production source while it runs.
- Exact next action: collect the fresh repetition to a normal terminal outcome
  or its bounded timeout, audit accepted contracts and owned process drain, and
  record actual release-gate coverage without mixing old fixture/source pins.

### 2026-10-18 — M11 v15 live retry exhaustion and v16 repair

- The full-budget v15 repetition progressed through twenty real Sandboxes.
  All twenty stopped and returned host verification events: sixteen failed
  and four passed, including the two rejected storage trials.
  Money exhausted initial/local/reviewer repair; storage passed its worker and
  conductor checks twice, but source-only Ruff import formatting rejected both
  integrations. Protected contracts no longer failed Ruff; real bounded check
  feedback now persisted as IntegrationCheckFailed rather than RuntimeError.
  No integration/ref publication or supervisor call occurred.
- The last integration failure left storage PENDING after INITIAL, LOCAL_REPAIR
  and REVIEW_REPAIR kinds were all consumed. Scheduler.claim_ready computed no
  allowed next kind but merely continued, leaving the row derivably ready.
  ControlService repeatedly prepared unused workspaces and retried that row.
  Read-only inspection proved six attempts but 303 snapshot.json files, zero
  active attempts and zero active integration intents. This is a confirmed
  non-progress loop, not a benchmark timeout or accepted result.
- Stopped only the verified v15 benchmark Python process tree after asserting
  no active attempt/integration and an empty wsb inventory. taskkill stopped
  the owned launcher, Python, model server and current Git child; exec50180
  collected exit 1. A second native process/inventory audit proved no Python,
  llama or guest runner and no Sandbox remained. Original journal, DB, failed
  attempts and snapshots remain intact; its RUNNING DB state is retained as
  interruption evidence, not silently reset or counted as a completed trial.
- New tests/m11/test_retry_exhaustion.py reproduces legacy exhausted PENDING
  history and quiescent blocked project state. Initial focused run exit 1:
  2 failed in 1.36s, logs/m11-retry-exhaustion-red-20261018.{log,xml}.
- Planned v16 change: Scheduler settles an exhausted ready task as BLOCKED in
  its existing claim transaction (no extra attempt, CAS/version preserved).
  A no-ready-task conductor job transitions through PAUSING to PAUSED before
  its durable receipt. This handles prior exhausted state without quota resets
  and prevents endless workspace preparation. Architecture/checks unchanged.
- Current pending processes: none. Exact next action: implement these two small
  state repairs, run focused/full v16 regression and package inspection, then
  model-free end-to-end quiescence validation. Keep the interrupted v15 root.

- Implemented v16 in scheduler/scheduler.py and conductor/control.py. Exhausted
  PENDING history now settles BLOCKED under the existing claim transaction;
  repeated claims are idempotent and add no attempt. No-ready jobs finish
  PAUSING->PAUSED before their durable receipt, including legacy pending rows.
- Focused M7/control/new regressions exec61564 exit 0: 47 passed in 39.16s,
  logs/m11-v16-state-focused-20261018.{log,xml}. Added a combined control+real
  scheduler regression proving one preparation, no new attempt, task BLOCKED,
  project PAUSED and a completed receipt; all 3 quiescence cases passed in
  2.19s, exit 0, logs/m11-v16-quiescence-20261018.{log,xml}. Scoped Ruff and
  compilation pass. Review diff logs/m11-state-repairs-20261018.patch.
- Marked ONLY the interrupted v15 journal as blocked with explicit reason
  retry_exhausted_scheduler_spin using the validated Journal API. Original
  record retained at logs/m11-v15-interrupted-original-record.json; interruption
  evidence at logs/m11-v15-interruption-20261018.json. Its DB remains untouched.
  Its generated summary is 0 completed, 1 blocked, 71 pending, release false.
- V16 source SHA 7e413946f9b5d0ee2637d3ba47f85e5557e3650bc40296930656751d1d8d5f0d.
  Offline wheel build/isolated inspection passed, logs/m11-wheel-v16-20261018-
  {build,inspection}.log. Full v16 regression exec79226 is running, command
  .venv/Scripts/python.exe -m pytest -q -p no:cacheprovider tests --basetemp
  build/m11-regression-v16-20261018 --junitxml logs/m11-regression-v16-20261018.xml,
  redirected to matching .log. No live inference or guest remains.
- Exact next action: collect exec79226, record final source/wheel/log hashes,
  refresh current handoff and retain M11 as in_progress. Representative
  acceptance and the full matrix/cancellation/recovery release gates remain open.

### 2026-10-18 — M11 final v16 qualification and next repair gate

- Collected full regression exec79226 exit 0: 890 passed, one known Windows
  physical-symlink privilege skip in 341.50s. Logs
  logs/m11-regression-v16-20261018.{log,xml}; 891 total test cases, no errors or
  failures. Scoped lint/compile and the offline v16 build/isolated inspection
  pass. Final source SHA:
  7e413946f9b5d0ee2637d3ba47f85e5557e3650bc40296930656751d1d8d5f0d.
  Wheel SHA c486561354758c882b33bf8419f6ba862732dac5c0444ae209603bc12d2010c0,
  build/m11-wheel-v16-20261018/localforge-0.1.0.dev0-py3-none-any.whl.
- Final native audit: qualified wsb inventory empty; no Python, llama, guest
  runner or Git process belonging to the interrupted benchmark remains. No
  pending tool session. Approved plan hash still a45e8ffb31131b0f12606a233cecc
  54937e5c647011c96a0217896defb78e302 (wrapped for readability). No dependency,
  model/slot/token cap, check requirement or architecture change; zero supervisor
  calls this turn. The single completed M9 smoke was not repeated.
- Qualification and artifact hashes are saved in
  logs/m11-v16-qualification-20261018.json and current machine checkpoint
  logs/m11-checkpoint-2026-10-18.json. Updated progress/implementation handoffs,
  docs/benchmarks.md, docs/security.md and docs/release-v0.1.md. Release remains
  unqualified: zero completed representative trials, 1 explicitly blocked v15
  diagnostic and 71 pending matrix entries; do not mix old source/fixture pins.
- Remaining confirmed repair-input gap: Conductor.prepare always materializes
  integration_tip. In v15 the passing storage candidate was not retained as the
  next repair input after source Ruff failed, and its regenerated replacement
  failed the formerly passing task contract. This is consistent with the code
  path inspected; it is not proof that the local model alone caused the loss.
  The approved plan section 15 and M3 acceptance require cumulative repairs.
- Exact next action: add a model-free conductor regression that preserves the
  prior passing source while repairing a rejected integration candidate, then
  implement immutable source-fenced repair checkpoint/candidate reuse. Preserve
  original task-base flattening, protected-file/scope checks, CAS, stale-session
  fences and recovery provenance. Do not supply benchmark solution code or reset
  retained failures. Qualify that source before another fresh local repetition.
  Before two-worker live comparisons, audit sync trial Sandbox admission against
  the one-slot conductor gate; no two-worker measurement was run this turn.
- M11 status remains in_progress. No later milestone started; no Git commit made.

## 2026-10-18 — M11 cumulative repair input (work started)

- Re-read M11 and approved section 15: repairs must preserve cumulative edits
  while candidates retain a single original task-base parent.
- Inspected conductor preparation/publication, scheduler claims, recovery source
  records, exchange validation, tool baselines, and scripted retry fixtures.
- Planned edits: a conductor repair-snapshot helper, conductor preparation,
  scheduler ticket freshness fences, model-free cumulative repair tests, affected
  scripted retries, and current qualification/handoff documentation.
- Reuse only immutable frozen snapshots bound to settled attempt/source records;
  validate cumulative changes against the original Git base and current task
  scope. Keep protected files, candidate refs and rejected intents fenced.
- Preserve original task base through retries; claim against a separately fenced
  integration tip/task version/previous attempt. No architecture deviation,
  benchmark solution code, supervisor call or old-root reset is authorized here.

### M11 cumulative repair implementation checkpoint (v17; validation running)

- Added `conductor/repair_inputs.py`; preparation now seeds fresh worktrees from
  immutable settled checkpoints, preserving the first attempt's original base.
  Partial implementation failures freeze only after the completion fence.
  Before-edit failures and interruptions retain their immutable prior input.
- The complete inherited delta is checked against the Git base and task scope.
  Candidate reuse validates source/ownership records, frozen bytes, candidate
  ref/tree/parent and a durable rejected intent. New repair-input records bind
  prior session/version/checkpoint to the new claimed source. Recovery and
  publication independently validate the resulting cumulative scope.
- Scheduler tickets now fence integration tip, task version and previous
  attempt/version separately from the original task base. Legacy tickets keep
  their prior current-tip behavior. No SQLite schema migration is required.
- Updated scripted retries to update existing files with exact preimages;
  they no longer recreate files that should have survived a failed check.
- First red run: 7 failed, 27.48s (`logs/m11-repair-red-20261018b.*`); fixture
  dependency-argument mistakes were then corrected. Focused intermediate runs:
  57 passed/4 failed before scripted-provider adjustment; 20 passed/60.19s;
  67 passed/165.41s; 23 passed/83.26s. The final interrupted-input case was
  added before the full regression started.
- Current source SHA: `ba56adf0d335d024d09aa9b5169acd202d5a9e958f1e3ab8180567dd690d60ae`.
  Offline wheel SHA: `561103438012ebfc3e6c283591631ff9550c2ef6d2e8308cb28b99bc2306dcf2`.
  Wheel path: `build/m11-wheel-v17-qualified-20261018/localforge-0.1.0.dev0-py3-none-any.whl`.
  Isolated inspection and exact packaged repair-module byte comparison pass.
  Scoped Ruff and compileall pass. The initial restricted-token wheel build
  failed on backend temp-directory permissions; the scoped elevated offline
  build passed without changing dependencies.
- Full regression running: `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider tests --basetemp build/m11-regression-v17-20261018 --junitxml logs/m11-regression-v17-20261018.xml`.
  Output: `logs/m11-regression-v17-20261018.log`; exec session 95401; launcher
  Python PID 42780, child 42612 at native preflight. No model/guest was active;
  `wsb list --raw` was empty. Do not claim full regression or a new live result yet.
- Review diff: `logs/m11-cumulative-repair-v17-20261018.patch`. Qualification
  record currently marks full regression pending. Next: collect full result,
  recheck source/package pins, then run a fresh cloud-disabled one-worker trial.

### M11 v17 full qualification and live restart

- Full regression completed: **902 passed, 1 known skip, 412.50s**, exit 0;
  JUnit has 903 tests, zero errors/failures. Scoped lint/compile, isolated wheel
  inspection and exact packaged repair module bytes pass. Final source/wheel
  hashes remain ba56adf0... and 56110343... as recorded above.
- Initial fresh v17 trial exited 1 before any task claim or guest. Project is
  READY, five tasks pending, zero attempts. Journal and summary record blocked
  execution_failed; preserve `build/m11-v17-live-20261018` without reset.
- No-inference startup probes identified the unchanged post-load 512 MiB gate:
  measured 399 MiB free in `logs/m11-model-readiness-v17b-20261018.log`.
  Models unloaded on failure; native inventory and owned process audit empty.
- User freed GPU memory and asked to check again. New readiness probe passed
  with **1949 MiB free after model load**; log
  `logs/m11-model-readiness-v17c-20261018.log`. Its diagnostic model stopped.
- Started a fresh live repetition with the same v17 source:
  `.venv/Scripts/python.exe -m localforge.benchmarks.harness --root build/m11-v17b-live-20261018 --assets-root . --project expense_cli --workers 1 --reviewer enabled --supervisor disabled --enable-qualified-fastapi-runtime --timeout-seconds 7200 --max-trials 1`.
  Output `logs/m11-v17b-live-20261018.log`; exec session **54430** RUNNING.
  First status: project RUNNING, one active attempt/four pending tasks, first
  worker read and patch complete, trusted check starting. No success claimed.
- Production source is now frozen until this trial drains. No supervisor call,
  fixture edit, policy relaxation, old-root reset or unrelated process stop.

### M11 v17b live trial finished (2026-10-18)

- Exec session 54430 collected, exit **1** because full project acceptance was
  false. The trial itself completed/reported in **693.976836s**; its summary
  records 1 completed, 71 pending and release_gate_passed false.
- Project `27510c48-7c4c-424f-8722-1ef9873a97a2` settled **PAUSED**, version 5.
  Tasks: **1 integrated (export), 3 blocked, 1 pending**. Eight attempts: six
  implementation failures, one protocol failure, one passed/published attempt.
  One integration published; no active attempt or unresolved integration remains.
- Four repair-input records exactly match previous immutable checkpoints.
  Nine prepared snapshots remained bounded; no repeated preparation spin.
  Export passed worker checks, independent conductor verification and the
  integration trial before publication. This is not full project success.
- All six Sandbox ownership records are stopped. Six verification events were
  recorded: four pass, two fail. Final native inventory empty; no owned Python,
  llama-server, guest runner or Sandbox client remains. No process is pending.
- Live report: 39 local responses, 8 context compactions, 78,979 input and 6,170
  output tokens, zero supervisor calls/cost. 162 whole-host resource samples;
  minimum sampled free VRAM **1563 MiB**. Cancellation/recovery fields remain
  null, so their release gates remain open.
- Read-only evidence: `logs/m11-v17b-live-final-evidence-20261018.json`.
  Original record/report/root retained; no resets. Source hash rechecked unchanged:
  `ba56adf0d335d024d09aa9b5169acd202d5a9e958f1e3ab8180567dd690d60ae`.
  Current checkpoint, handoff, benchmark/security docs and draft release report
  now reflect this completed negative result. All historical handoff bytes kept.
- Next concrete repair: completion grammar currently allows up to 64 free-form
  requested_check_ids. Storage passed its worker check, then generated repeated
  task.storage strings until a 1024-token length stop and protocol failure.
  Evidence: retained storage worker audit and
  `logs/m11-v17b-completion-schema-evidence-20261018.json`. Bind approved IDs
  and array length, with independent WorkerSession validation and model-free tests.
- Also require repair workers to inspect inherited changed Python source; money
  and summary repairs repeatedly requested an empty current git_diff against
  their already-seeded input. Preserve bounded context, scope and protected reads;
  do not provide benchmark solution code. Qualify the next source/wheel before a
  new cloud-disabled live root. Shared Sandbox admission remains to audit before
  two-worker trials. M11 stays in progress; no final V0.1 release claim.

## 2026-10-18 — M11 completion grammar and repair inspection (v18 work started)

- Resumed the exact v17b handoff and re-read M11 acceptance. The previous root
  is complete with acceptance false and remains unchanged. No process pending.
- Plan: constrain completion requested_check_ids to the approved tool-session
  IDs and a bounded array, independently validate IDs in WorkerSession, and
  require bounded reads of inherited changed Python files before repair actions.
- Files: tools/registry.py, agents/worker.py, conductor/service.py; new/updated
  model-free grammar and cumulative repair fixtures; qualification/handoff docs.
- Preserve source/ownership/scope/CAS fences, original task base and frozen
  benchmark fixtures. No solution code, supervisor calls or cap relaxation.
  Qualify source/package before a fresh cloud-disabled live repetition.

### M11 v18 implementation and validation checkpoint

- Reproduction: 5 failed / 2 passed in 5.30s (`logs/m11-v18-red-20261018.*`).
  Three grammar cases exposed missing ID/length bounds; a scripted provider
  bypassed approved-check validation; repair could call git_diff without
  inspecting inherited source.
- Dynamic completion schemas now use approved IDs and maxItems <= approved
  count (empty policy binds []). WorkerSession independently rejects unapproved
  completion IDs, even if a provider ignores the schema. Duplicate rejection
  remains in the typed completion contract.
- Repair inspection now includes inherited changed, existing, scoped Python
  files, using the same 1024-byte verified read gate as trusted pytest inputs.
  Initial attempts keep existing behavior; absent/read-only files are excluded.
- Focused suite: 74 passed / 95.64s; source lint/compile pass. Updated wheel
  inspection checks the new completion constraints. Offline build and isolated
  inspection pass, and all 96 packaged Python files match workspace bytes.
- Source SHA: d1124b2b6b0728191c419f3b5e9ab006e8fc2d6538957fcf3002ec6b665a4ccd.
  Wheel: build/m11-wheel-v18-20261018/localforge-0.1.0.dev0-py3-none-any.whl;
  SHA: a33a6f0c800d6c66b31b4ece20cc356d0fd1c4eda797602defde0cf7eb39c4c7.
  Evidence: logs/m11-v18-qualification-20261018.json.
  Production diff: logs/m11-v18-implementation-20261018.patch.
- Full suite RUNNING: exec session 41973. Command `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider tests --basetemp build/m11-regression-v18-20261018 --junitxml logs/m11-regression-v18-20261018.xml`; stdout/stderr matching .log. No full pass or new live result claimed yet.
- Once full checks pass, recheck source/package pins and native inventory, then
  run a new cloud-disabled one-worker trial. Preserve every prior root. No
  supervisor call, benchmark fixture edit, architecture deviation or cap change.

### V18 full qualification passed; fresh live trial started

- Full suite: **910 passed, 1 known symlink skip, 409.60s**, exit 0.
  JUnit: 911 tests, no failures/errors. All qualified package/source pins match
  the v18 checkpoint above; architecture and fixture pins unchanged.
- Native preflight: no Sandbox, no owned model or guest, about 6209 MiB free
  GPU memory before loading (the normal 512 MiB post-load gate remains enforced).
- Started fresh `.venv/Scripts/python.exe -m localforge.benchmarks.harness --root build/m11-v18-live-20261018 --assets-root . --project expense_cli --workers 1 --reviewer enabled --supervisor disabled --enable-qualified-fastapi-runtime --timeout-seconds 7200 --max-trials 1`.
  Exec session **64115** RUNNING; output `logs/m11-v18-live-20261018.log`.
- Freeze production source until the run drains. No successful result is claimed
  yet. Preserve all previous roots, completed negative results and source pins.

### V18 live observations (source remains frozen)

- Money exhausted attempts; one patch response truncated inside generated code
  (repeated numeric literal), separate from completion-ID generation.
- Storage passed its worker check and completed normally with requested IDs
  [task.storage], finish_reason stop, **70 output tokens**. Evidence:
  logs/m11-v18-live-completion-evidence-20261018.json. Independent conductor
  verification passed and created a candidate; integration rejected five Ruff
  errors. The prior v17b 1024-token completion-ID loop did not recur here.
- Storage repair reads the inherited implementation and protected test before
  other tools, proving the inspection gate active. It then repeats git_diff /
  unchanged functional checks without an accepted edit and exhausts local work.
- Concrete next blockers from read-only inspection: task policy contains only
  required_command_ids=[task.storage], and Conductor uses that same list as
  ToolSession.allowed_check_ids, so Ruff is unavailable to this repair even
  though it is a trusted project-profile lint check. Audit a deterministic,
  profile-owned syntax/lint allowance; never derive authority from model text
  or untrusted check output, and preserve task-required acceptance checks.
- Failure propagation also loses the outstanding integration cause: initial
  storage feedback is INTEGRATION with check_id=ruff; the unchanged local
  repair is IMPLEMENTATION/WorkerLimitError with check=null. previous_attempt_items
  currently reads only the immediate attempt, so reviewer repair loses the
  original Ruff evidence. Preserve source-bound unresolved check evidence across
  non-progress failures, with bounded context and immutable lineage.
- Excerpts are repeatedly tail-truncated (320 -> 120 -> smaller), often retaining
  only Ruff/pytest footers. Investigate bounded actionable diagnostic selection
  and explicit guidance that git_diff is relative to the already-seeded attempt
  input. No benchmark solution code or production edit has been supplied.

### V18 live result and final checkpoint

- Exec session 64115 collected, exit **1** because acceptance was false. The
  repetition completed/reported in **1289.347004s**; summary 1 completed,
  71 pending, release_gate_passed false. Project PAUSED version 5.
- Tasks: **1 integrated (export), 3 blocked, 1 pending**. Ten attempts: seven
  implementation failures, one protocol failure (generated-code truncation),
  one passed candidate rejected by integration lint, one passed/published.
  Integration records: one REJECTED, one PUBLISHED; no active attempt or intent.
- Storage and export completion IDs are approved and finish_reason stop. Storage
  used 70 tokens; the former free-form completion-ID loop did not recur.
  Repairs performed the inherited-source reads required by the new gate.
- Six repair inputs match their immutable prior checkpoints. Snapshot accounting
  distinguishes **10 worker-input snapshots** from **2 verification workspaces**;
  there is no preparation spin. Prior v17 total snapshot counts included a
  verification workspace too; retain original evidence without rewriting it.
- All **12** Sandbox ownership records are stopped, and all 12 verification
  events are recorded: seven pass, five fail. Native cleanup confirms empty
  inventory and no owned model/guest/Python process. No process is pending.
- Metrics: 57 local responses, 122269 input / 7480 output tokens, 16 context
  compactions, 273 whole-host resource samples, minimum sampled free VRAM
  **1638 MiB**, zero supervisor calls/cost. Cancellation/recovery remain null.
- Final evidence: logs/m11-v18-live-final-evidence-20261018.json;
  native cleanup: logs/m11-v18-native-cleanup-20261018.json.
  Qualification, checkpoint, current handoff and release/security/benchmark docs
  updated. Historical implementation bytes preserved. Production source remains
  d1124b2b6b0728191c419f3b5e9ab006e8fc2d6538957fcf3002ec6b665a4ccd.
- Exact next work: audit deterministic project-profile syntax/lint allowance for
  repairs (required IDs currently double as the only allowed checks), retain
  source-bound outstanding check evidence across later WorkerLimitError/no-edit
  attempts, preserve actionable bounded diagnostics, and clarify that git_diff
  is relative to the seeded attempt input. Never infer tool authority from model
  text/output or drop required acceptance checks. Add model-free regressions and
  requalify source/package before a fresh cloud-disabled trial. No benchmark
  solution code, fixture change, cap relaxation, M9 smoke or final release claim.

### 2026-10-19 — V18 handoff finalized after midnight

The v18 artifact names retain the 2026-10-18 run-start date. Source/package pins
are rechecked and unchanged; native cleanup is empty and no process is pending.
M11 remains in progress. The exact next action above is current.

## 2026-10-23 — M11 v19 repair diagnostics plan

- Resumed from the qualified v18 negative live result; M11 remains in progress.
- Inspected the approved verification/M11 requirements, Python profile, conductor
  session/verification paths, immutable failure feedback, verified output excerpts,
  and scripted repair/inspection fixtures. The existing profile owns fixed syntax
  and lint descriptors; exposing those alongside task-required IDs does not add
  commands or change task acceptance authority.
- Planned source: conductor/service.py, conductor/feedback.py, verification/engine.py
  and a small verification/excerpts.py helper. Planned regressions: repair context,
  trusted optional check access, and actionable bounded diagnostic excerpts.
- Preserve at most one older check-bearing failure along the validated same-task,
  same-base previous-attempt chain when the immediate failure lacks check evidence.
  Label it historical, retain it through reviewer feedback, and keep byte budgets.
- Run model-free red/focused/full checks, scoped lint/compile, offline packaging and
  isolated inspection before a fresh cloud-disabled live root. No source edits during
  that run; preserve old roots and all policy, scope, CAS and guest boundaries.
- ContextProvider intentionally admits only the immediate previous attempt item.
  Preserve that fence: embed the validated older check as labelled historical data
  within that item, rather than introducing an independently admitted older item.

## 2026-10-23 — M11 v19 implemented; full regression running

- Production changes: workers may select profile-owned syntax/lint checks alongside
  task-required IDs; independent conductor verification remains task-required.
  A no-check failure retains one checksum/source-bound historical check from the
  actual same-task/same-base decreasing-ordinal lineage (at most eight older
  ancestors). It stays inside the immediate previous item and survives review and
  deterministic compaction. Verified excerpts retain a recognizable diagnostic
  and following context within the existing 512/320/120/80/40/16-byte bounds.
- Added tests for optional compileall/Ruff with unchanged required verification,
  forbidden future/global/type/integration check access, historical provenance and
  checksum rejection, missing optional records, immediate-check precedence,
  reviewer delivery under a tight context budget, and verbose diagnostic footers.
- Corrected red suite: 11 failed, 36 passed in 38.69s, logs/m11-v19-red-corrected-20261023.*.
  Early focused runs exposed test-fixture mistakes (strict enum, callback return)
  and an artificially undersized historical-context budget; production caps stayed
  unchanged. The corrected historical conductor scenario passed in 7.59s.
- Final focused run active: session39547, 81 cases, command pytest -q -p
  no:cacheprovider tests/m11/{test_required_inspection,test_repair_context,
  test_check_feedback,test_cumulative_repair,test_worker_grammar}.py; XML/log
  logs/m11-v19-focused-qualified-20261023.*.
- Full suite active: session89218. Command .venv/Scripts/python.exe -m pytest
  -q -p no:cacheprovider tests --basetemp build/m11-regression-v19-20261023
  --junitxml=logs/m11-regression-v19-20261023.xml; matching stdout/stderr .log.
  Elevated file access is required for protected fixture/build directories.
- Scoped Ruff E4,E7,E9,F,I and compilation pass. Offline uv build and isolated
  scripts/inspect_m11_wheel.py pass; build/m11-wheel-v19-20261023 development wheel.
  No live model or guest has started. Full regression and source-consistent live
  qualification remain pending; no architecture deviation or supervisor calls.

## 2026-10-23 — M11 final v19 qualification restarted

- Corrected short diagnostic output to preserve all bytes when it already fits;
  the omission flag remains accurate. Added a verified-artifact regression.
  The earlier full regression was stopped only through its two identified owned
  Python PIDs (15784/35656), exit -1; its root/log remains intact. The preceding
  focused source passed 81 cases in 121.70s but is not the final source pin.
- Final source a5c0aadc21dfe869adbf98770821172982b2340397938457c7729d05ac184768.
  Fresh full regression active session66840, root build/m11-regression-v19-final-20261023,
  logs/m11-regression-v19-final-20261023.*. Final focused 82-case run session23471,
  logs/m11-v19-focused-verified-20261023.*. Collect exits before live work.
- Fresh offline wheel build/m11-wheel-v19-qualified-20261023/
  localforge-0.1.0.dev0-py3-none-any.whl SHA
  dd8d9ddc329b3bb269beaa43065fbd3debb8255d1d1cbd0aa155a6ff53e85206.
  Isolated inspection, scoped lint/compile and all 97 packaged Python byte matches
  pass. logs/m11-v19-qualification-20261023.json explicitly records pending tests.
- Read-only replay of the actual hash-verified v18 Ruff artifact (2188 bytes)
  preserves I001 and the storage path at 120/80 bytes, rather than the prior footer;
  even 16 bytes retain the I001 identifier. Evidence
  logs/m11-v19-prior-ruff-replay-20261023.json. No model or Sandbox invocation.
- Native preflight found an empty Sandbox inventory and no live model/guest process.
  GPU then had 5454 MiB free before model load; the qualified post-load 512 MiB
  admission remains unchanged and will be checked by a fresh benchmark start.

## 2026-10-23 — M11 full-suite path fixture correction

- Final-source focused suite passed 82 cases in 122.35s. Full regression exit1:
  924 passed, one known symlink skip, one failed in 425.43s. Failure was the native
  deadline fixture initialization before any model/job: Git rev-parse rejected
  the expanded test root with `fatal: '$GIT_DIR' too big`. No project/attempt was
  created. logs/m11-regression-v19-final-20261023.* retains the failure.
- Reproduced the same init error at an equally long fresh root, while a short-root
  replay reached benchmark_timeout and passed drain/PAUSED assertions. Evidence
  logs/m11-v19-deadline-path-proof-20261023.log. No production change or timing
  relaxation was made. tests/m11/test_deadline_drain.py now uses the same short
  tmp_path_factory pattern as other native Git fixtures. Its independent long-
  parent run passes; logs/m11-v19-drain-20261023.*. Scoped Ruff passes.
- Fresh full suite active session1338: .venv/Scripts/python.exe -m pytest -q
  -p no:cacheprovider tests --basetemp build/m11-r19-20261023
  --junitxml=logs/m11-regression-v19-qualified-20261023.xml; matching .log.
  Source/package pins are unchanged (a5c0aadc... / dd8d9ddc...); do not count the
  prior failed full suite as a pass. Live trial remains gated on the new exit.

## 2026-10-23 — read-only Sandbox admission audit

- Confirmed the pending two-worker admission concern without changing source:
  runtime._CheckDispatcher acquires conductor._sandbox_slot; conductor final task
  verification also acquires it. Threaded integration enters runtime.trial_verify
  through service.py's manager.integrate/to_thread and calls asyncio.run directly,
  without the shared Sandbox semaphore. It can overlap another logical worker's
  check when two workers are selected. runtime.final_verify runs only after all
  selected worker jobs finish, so the current one-worker diagnostic stays serial.
- Keep two-worker comparisons gated. A later source change should acquire shared
  admission from the owning event loop before threaded integration, account for
  recovery entry points, and prove mutual exclusion plus cancellation without
  cross-loop semaphore waits. Do not modify this source during the qualified live
  trial or combine the resulting source pins into a release matrix.

## 2026-10-23 — M11 v19 qualified; live trial running

- Full regression exit0: 925 passed, one known symlink privilege skip in 433.49s
  (926 cases), logs/m11-regression-v19-qualified-20261023.*. Final focused 82 passed
  in 122.35s; separate short-root deadline/drain case passed in 3.48s. Scoped lint
  including the fixture correction and compile pass. Offline wheel and isolated
  inspection pass; all 97 packaged Python files match the final source bytes.
- Source a5c0aadc21dfe869adbf98770821172982b2340397938457c7729d05ac184768;
  wheel dd8d9ddc329b3bb269beaa43065fbd3debb8255d1d1cbd0aa155a6ff53e85206.
  Qualification logs/m11-v19-qualification-20261023.json; every recorded artifact
  hash was rechecked before live work. Approved plan/fixture/model/runtime pins
  and context/output/resource caps unchanged; no architecture deviation.
- Native preflight: GPU 8151 MiB total, 2202 used, 5606 free, utilization0;
  empty Sandbox inventory; no live model/guest process before start.
- New live process active exec session27803, log logs/m11-v19-live-20261023.log.
  Command .venv/Scripts/python.exe -m localforge.benchmarks.harness --root
  build/m11-v19-live-20261023 --assets-root . --project expense_cli --workers 1
  --reviewer enabled --supervisor disabled --enable-qualified-fastapi-runtime
  --timeout-seconds 7200 --max-trials 1. Collect the exit before source edits.
  Root was absent before launch. No earlier trial/root was reset or reused.
- Checkpoint logs/m11-checkpoint-2026-10-23.json and current byte-preserved
  implementation.md handoff record the live process and exact next evidence action.
  M11 remains in progress; no successful project or release result is claimed yet.

## 2026-10-23 — v19 native guest failures observed; no source edits

- Live model admission passed and workers started; GPU free memory remained above
  the qualified gate. Four completed Sandbox invocations so far returned guest
  ExitCode1 before any verified result; every owned guest stopped. The first
  two CLI transcripts show start/list/exec(ExitCode1)/stop/list, with no writable
  output share after the failed runner. Four environment failures plus local
  repair/protocol failures are retained; no accepted task yet. Trial still active
  session27803. This is not evidence of generated-code check failure or success.
- Prepared build/m11-v19-guest-diagnostic.py for AFTER the trial is complete/reported
  and its session has exited. It uses the trusted fixed M6 add/test fixture in a
  fresh root, with the same qualified runner/runtime and ordinary verifier.
  A diagnostic subclass captures runner stderr inside the guest, retrieves at
  most 240 bytes as numeric exit data, and preserves the runner's nonzero status.
  No writable host share is opened on failure. Existing adapter finally/ownership
  teardown remains in effect. Diagnostic output is private untrusted data, never
  a verification result. The helper guards the completed trial and empty native
  inventory before starting. No production source, cap or execution fence changed.

## 2026-10-23 — guest trust prerequisite identified; v20 admission plan

- Trusted fixed-fixture native diagnostic exited1 after its wrapper caught an
  Application Control refusal to start runner.exe (wrapper exit91, not a runner
  check exit). Bounded private error explicitly names Application Control.
  The probe opened no writable host share and its guest stopped.
- Runner raw SHA matches qualified 534a8997...; Authenticode NotSigned, only $DATA
  stream (no Zone.Identifier), no user code-signing identity available. Host's
  VerifiedAndReputablePolicyState=0. A separate no-mapping/no-network read-only
  disposable guest reports value1 (enforcement), build10.0.26100.0; its CiTool
  policy enumeration returned an error, so an empty policy list is unavailable
  evidence, not proof of no policy. That guest stopped. User confirmed Personal PC.
  All host/guest security settings remain unchanged. Native execution needs an
  approved signing/guest-trust route before more live benchmark qualification.
- Complete unaffected M11 work next: service.py will hold its existing Sandbox
  semaphore on the owning event loop across threaded integration verification.
  Add deterministic real-conductor tests proving admission during pass/reject
  callbacks and release after failure. Recovery runs before worker admission;
  final project verification runs after selected jobs drain. Preserve those
  scheduling constraints; never await an asyncio semaphore from the trial thread.
- New source cohort v20 needs fresh focused/full regression, scoped lint/compile,
  offline wheel/isolated inspection and source/package hashes. Its live qualification
  stays explicitly blocked by the observed guest trust prerequisite; do not rerun
  a model benchmark against a known blocked runner or combine v19 pins into v20.

## 2026-10-23 — M11 v20 shared admission implemented

- Added tests/m11/test_sandbox_admission.py. Both real-conductor threaded cases
  failed red with admission unlocked before/after trial verification (2 failed,
  7.28s). Each schedules a contending guest on the owner loop and checks that it
  enters only after the integration callback drains, on publication and rejection.
- Conductor now acquires existing integration and Sandbox semaphores on the owner
  loop before entering manager.integrate in its worker thread. Threaded code never
  awaits the asyncio semaphore. No new execution backend, scope or policy change.
- Focused exit0: 51 passed in 127.13s, logs/m11-v20-focused-20261023.*. Includes real
  runtime wiring, cumulative repairs, deadline drain, pass/reject admission/release
  and existing cancellation behavior. Scoped lint and compile pass.
- Source c04fd0ba653cc64bcf9b08d9dc8545cdfa20516b35490c367b0a0edb1949729f.
  Full suite RUNNING session12275: .venv/Scripts/python.exe -m pytest -q
  -p no:cacheprovider tests --basetemp build/m11-r20-20261023
  --junitxml=logs/m11-regression-v20-qualified-20261023.xml; matching .log.
  Fresh wheel build/m11-wheel-v20-20261023 built offline; isolated inspection
  passes. No native model/Sandbox process is running; only the model-free suite.
- Guest trust remains an independent measured prerequisite: Personal PC host SAC0,
  fresh guest SAC1; exact unsigned runner blocked. No host/guest policy changed.
  Documentation docs/m11-guest-trust-blocker.md records observed facts, unavailable
  CiTool enumeration, Microsoft references and exact native qualification needed.
  Do not start another model benchmark while this prerequisite is known to fail.

## 2026-10-23 — v20 model-free qualification complete; native trust blocked

- Full exec session12275 collected exit0: 927 passed, one known Windows symlink
  privilege skip in 442.61s; logs/m11-regression-v20-qualified-20261023.{log,xml}.
  Focused51 passed, lint/compile, offline wheel and isolated inspection pass.
  All97 packaged Python modules exactly match source. No v20 live trial started.
- Sealed logs/m11-v20-qualification-20261023.json after full-suite completion.
  Source c04fd0ba653cc64bcf9b08d9dc8545cdfa20516b35490c367b0a0edb1949729f;
  wheel bbab8269db9b277af7cbef3b0300e462696a4a097a6d3c4597b70605b7df9880.
  Plan, fixtures, model/runtime pins and qualified caps remain unchanged.
- User confirms Personal PC and no certificate available. Official SAC FAQ has
  no individual-app exception; .wsb configuration exposes no SAC toggle. No
  supported guest-only trust remedy has been established. Host SAC already off;
  fresh guest enforces. Security policy unchanged; no implicit bypass attempted.
- Updated current checkpoint/handoff, benchmarks, security and draft release
  report. Historical handoff bytes preserved exactly. Old v19 trial/diagnostics
  remain unsuccessful infrastructure evidence, not v20 qualification. M11 remains
  in_progress: native trust, renewed native qualification, representative
  acceptance, full72 comparisons, per-trial cancellation/recovery and release
  decision remain open. Do not rerun model benchmarks against a known blocked
  runner. No new cloud calls or architecture deviation.

## 2026-10-24 — M11 stall audit and v21 workflow correction

- User asked to diagnose days of M11 stagnation and fix it. Audit found native
  readiness was never exercised before model work, lifecycle fields required by
  the release gate had no production writer, and the gate required every comparison
  outcome to succeed beyond the approved plan's measured/reproducible results.
  See docs/m11-stall-audit.md for the concrete replacement and retained evidence.
- Three read-only/implementation delegates were started while proactive delegation
  was enabled. All stopped at an account usage limit before editing source; primary
  agent completed the implementation. The first native diagnostic launch was also
  not executed because automatic approval review could not complete at that limit.
  On continuation the normal approval path succeeded; no review bypass was used.
- Fixed native diagnostic session63094 exit0; log logs/m11-guest-ci-events-20261024.log.
  Exact existing runner and base runtime pass compileall/pytest/Ruff. Guest SAC2,
  activation events name evaluation policy, no launch refusal. Host SAC0 and boot
  time 2026-10-24 10:57:11.5 Asia/Karachi recorded in host-environment log. No security
  setting or signing identity changed. The reason for environment change is unknown.
- V21 preflight uses a fresh trusted minimal fixture, selected pinned runtime and
  ordinary verifier before benchmark seeding/model/project work. Failure preserves
  evidence and halts the suite. The new operational producer runs real native
  cancellation/recovered ownership checks on both images plus M10 control/recovery
  regression. Gate revalidates raw artifacts and source/settings pins. Quality
  comparison coverage and unsuccessful outcomes are reported separately. Release
  still requires all matrix measurements, three successful repeats in at least one
  configuration per project, operational qualification and unchanged comparison pins.
- First focused preflight run: 4 passed,1 failed due using public admission instead
  of manager.require_admitted; corrected. Combined48cases:47passed,1tamper-handler
  failure; fixed LocalForgeError handling. Affected15cases then passed in3.32s.
  Scoped Ruff/compile pass. All failures and roots retained.
- Source 75c0a8adefe2812ee5db2702e9e099959ad262e34c4e9cf382e66e6a8b8619e2;
  wheel f09da7baa2f3ac0fd6146343730b61e9eb2594206e700ac6c39fe134006de685.
  Offline wheel and isolated inspection pass; all99 packaged Python modules match.
  Full regression session80210: pytest -q -p no:cacheprovider tests --basetemp
  build/m21r1 --junitxml logs/m11-v21-regression-20261024.xml; matching.log.
  Native operations session98641: scripts/qualify_m11_operations.py --root
  build/m21op1 --assets-root .; logs/m11-v21-native-operations-20261024.log.
  No quality-model trial or cloud call has started. Source remains frozen while
  these run. Current handoff preserves historical bytes; new checkpoint is dated24.

## 2026-10-25 — v21 evidence collected; representative expense trial started

- Milestone M11 remains in_progress. Inspected current source, M11 approved plan,
  stall audit, handoff and retained v21 validation logs. No production source edit.
- Old sessions80210/98641 are no longer available. Complete full regression log
  and JUnit show 945 passed, one known symlink skip, zero failures/errors in519.37s.
  Original process exit codes cannot be recovered; recorded as unavailable.
  Native operations producer log records passed=true; raw lifecycle artifacts and
  source/settings bindings independently revalidated with operational_qualification.
- Qualification collector build/m11-v21-seal-20261025.py exit0 (initial restricted
  read of wheel denied; normal approved elevated retry succeeded). Qualification
  logs/m11-v21-qualification-20261025.json preserves all artifact hashes. Source
  75c0a8adefe2812ee5db2702e9e099959ad262e34c4e9cf382e66e6a8b8619e2;
  wheel f09da7baa2f3ac0fd6146343730b61e9eb2594206e700ac6c39fe134006de685.
  All99 packaged Python modules equal source. Settings bc7a37d410d741d5b4402dfc5ac5fecdcae2f93e7752887cc2da1372cd178248.
- Before launch: empty wsb inventory, no Python/model process; only idle Windows
  Sandbox server. GPU8151MiB total/2250used/5558free. No security setting changed.
- Command .venv/Scripts/python.exe -m localforge.benchmarks.harness --root
  build/m21live1 --assets-root . --project expense_cli --workers1 (actual argv:
  --workers 1) --reviewer enabled --supervisor disabled
  --enable-qualified-fastapi-runtime --operations-evidence build/m21op1/qualification.json
  --timeout-seconds7200 (actual argv: --timeout-seconds 7200) --max-trials1
  (actual argv: --max-trials 1). RUNNING session35024; stdout/stderr
  logs/m11-v21-live-20261025.log, exit sidecar will be written on completion.
- Files: qualification/checkpoint, two ignored collection helpers, progress and
  implementation handoff. No architecture deviation or cloud call. Exact next
  action: collect trial and inspect acceptance/failures before expanding matrix.

## 2026-10-25 — v21 expense complete; integration metric repair planned

- Session35024 exited1 after reporting a completed unsuccessful measurement;
  exit1 is expected for a partial release matrix. Project PAUSED, export integrated,
  amounts/storage/summary blocked, CLI pending; 10 attempts, 62 local responses,
  zero supervisor calls. 13 project check guests plus one preflight all stopped.
  Final native inventory empty; no Python/model process, GPU2210MiB used/5598free.
- Sealed logs/m11-v21-live-final-evidence-20261025.json with original source/settings,
  report/record/summary/audit hashes and all stopped ownership hashes. Original
  metrics and roots remain immutable. First collector ran before process drain
  completed and found no exit sidecar; retry after session exit succeeded (exit0).
- Diagnosed native checks working, model repair/protocol failures, and one rejected
  storage integration for Ruff findings. Export repaired a missing import, passed
  worker/conductor/integration checks and published d9d26ae935f213cdf0a9e37a5a00368884955b0d.
- Concrete exporter bug: report.integrations.by_state={published:1,rejected:1}
  but exported integration_failures=0. metrics_from_report counts nonexistent
  aborted/failed states and omits the actual terminal rejected state.
- Next source cohort v22 will modify src/localforge/benchmarks/harness.py and
  tests/m11/test_runtime_metrics.py, add a real SQLite-report export regression
  across all integration states, and run focused/full/package validation and
  renewed operational qualification. No live source edit, policy/cap/model change,
  cloud call, or architecture deviation. Do not relabel v21 evidence as v22.

## 2026-10-25 — v22 integration metric corrected; qualification running

- Real SQLite-report regression failed red for rejected:0 rather than1;
  other four integration states passed (logs/m11-v22-metric-red2-20261025.*).
  Initial restricted pytest invocation could not access its basetemp; retained
  as an environment failure, then normal approved elevated invocation reproduced
  the actual product failure. Corrected exporter to count rejected integrations.
- Focused exit0:83passed/41.25s (benchmark/export, operational evidence and reports).
  Scoped Ruff and compileall exit0. Initial Ruff path was absent; used the pinned
  build/m6-runtime/ruff/ruff.exe with --no-cache. No runtime bytes changed.
- Offline wheel build initially failed on default user cache, missing setuptools
  under no-build-isolation, then restricted temp access. Final normal elevated
  build uses existing build/uv-cache and build isolation, exits0. Logs retained.
  Wheel build/m11-wheel-v22-qualified-20261025/localforge-0.1.0.dev0-py3-none-any.whl
  cf9d417dfd4081912b6234e17304915c96bd2ed5fe964f6a94ad5462b9075b5a.
  Isolated wheel inspection exit0; all99 packaged Python modules match source.
- Source8bafa8eecc0aa1ba672b0981fccc686782e0ea87e5165233dde1ddbecf5e6c88.
  Full regression RUNNING session3943, build/m22reg, logs/m11-v22-regression-20261025.*.
  Both-image native operations RUNNING session15053, build/m22op1,
  logs/m11-v22-native-operations-20261025.*. Exit sidecars persist eventual exits.
- Hash-validated historical report reanalysis returns integration_failures1,
  acceptancefalse; logs/m11-v21-metrics-reanalysis-v22-20261025.json explicitly
  excludes it from live matrix measurements. No v21 byte changed, no v22 model
  trial, no cloud call or architecture deviation. Next: collect both qualification
  processes and seal v22; investigate generic worker repair before more matrix work.

## 2026-10-25 — v22 qualification complete; M11 release still open

- Full session3943 exit0:950passed, one known Windows symlink privilege skip,
  zero failures/errors in469.16s. logs/m11-v22-regression-20261025.{log,xml,exit}.
- Operations session15053 exit0: fixed native preflights and cancellation/recovered
  ownership checks passed for both pinned images, followed by61 control/recovery
  regression tests in102.53s. build/m22op1/qualification.json revalidates raw
  lifecycle/regression artifact hashes against current source/settings and runner.
- Sealed logs/m11-v22-qualification-20261025.json; updated checkpoint dated25.
  Collector exit0, all99 wheel Python modules equal source. Source
  8bafa8eecc0aa1ba672b0981fccc686782e0ea87e5165233dde1ddbecf5e6c88;
  wheel cf9d417dfd4081912b6234e17304915c96bd2ed5fe964f6a94ad5462b9075b5a.
  Artifact hashes include full/focused regressions, lint/compile, offline wheel
  build/inspection, native qualification, approved plan and v21 diagnosis/evidence.
- Final wsb inventory empty; process audit found only idle WindowsSandboxServer,
  no Python/model/guest process. No pending exec session. No cloud calls, model,
  security setting, cap or architecture change. The source correction affects
  reporting only; it does not solve the observed local worker repair failures.
- Files modified: benchmark exporter, durable-report regression tests, benchmark/
  security/release documentation, new docs/m11-v21-expense-diagnosis.md, progress
  and implementation handoff. Ignored logs/build retain all helpers and evidence.
  Existing invalid UTF-8 in historical implementation.md prevented apply_patch;
  byte-preserving edits updated only the current handoff and preserved history.
- M11 remains in_progress. V21 live1/5 tasks integrated, acceptancefalse; no v22
  quality trial started and old result is not relabeled. Exact next action:
  investigate a generic local repair improvement against retained no-op,
  self-import and lint-regression cases, then qualify a new source cohort before
  fresh comparisons. Do not inject benchmark solutions into trusted prompts,
  reset old roots, repeat M9 smoke, or implicitly authorize cloud comparisons.

## 2026-10-25 — v23 repair import-presence investigation

- Resumed M11 from the sealed v22 checkpoint; no pending process. Inspected
  approved M11 contract, worker/tool grammar, import inspection, cumulative
  repair and retained v21 worker audits. No cloud/model call or source edit yet.
- Concrete trace: storage local repair deleted src/expense/storage.py after its
  functional check passed, then ran the check with that module absent. The
  missing-import gate covered only modules absent at initial inspection and
  did not reactivate after deleting a required imported module.
- Planned edits: conductor/inspection.py tracks existing writable exact import
  targets too; agents/worker.py tracks their presence from verified patch
  receipts and restores the creation gate after deletion. Add regressions for
  inherited modules, newly created modules, provider bypass, self-import/no-op
  rejection and restoration. Preserve all security policies and old evidence.
- This is a generic guard repair within M11, not a remedy established for every
  model quality failure. No benchmark solution or test-specific hint is added.

- Implementation complete for this guard. Before-fix regression: six failures/
  eight passes. Initial restricted-token runs failed only on pytest temp-path
  access; normal Windows token reproduced all six expected failures.
- Focused session38267 exit0:122pass/135.35s. Final import-presence suite19pass/
  1.63s. Scoped Ruff/compilation pass. First no-isolation build lacked setuptools;
  corrected offline isolated wheel build uses cached pinned setuptools and passes
  isolated inspection. All99 packaged modules equal current source.
- Current source3a8705a1a10ae60652905de0844a1cb3fa07508738144ede0c02dcf886a9aacc;
  wheela7c80b670360185e9b19ecac0a614e2f0a8737939459e41076afd06b7ca788bc.
- Full regression session17354 (build/m23-reg1) and native operations session20072
  (build/m23op1) running. Logs:logs/m11-v23-{regression,native-operations}-20261025.
  Current checkpoint records both; collector verifies old v21/v22 artifact hashes.

- Full session17354 exit0:961pass/one known symlink skip in482.88s. Operations
  session20072 exit0: both-image native lifecycle checks and61 regression tests
  in106.28s. Sealed logs/m11-v23-qualification-20261025.json; source and wheel
  match, all archived v21/v22 artifact hashes remain unchanged.
- One-action local prompt replay RUNNING session84387, root build/m23-replay1.
  Eight requests compare original and generic repair guidance on retained frames.
  Input2816/output1024, same qualified model/one slot, no generated code execution,
  no tool actions, no cloud calls, not a benchmark repetition or acceptance claim.

## 2026-10-25 — v23 qualified; negative generic-prompt replay retained

- Final full961pass/one known Windows symlink skip in482.88s; focused122pass,
  final import-presence19pass, scoped lint/compilation and offline wheel/inspection.
  Native both-image preflight/cancellation/recovered ownership and61 conductor
  control/recovery tests pass. Full17354/native20072/replay84387 all exited0.
- Source3a8705a1a10ae60652905de0844a1cb3fa07508738144ede0c02dcf886a9aacc;
  wheela7c80b670360185e9b19ecac0a614e2f0a8737939459e41076afd06b7ca788bc.
  All99 packaged modules match. Sealed v23 qualification and replay evidence.
  Archived v21/v22 artifacts were hash-revalidated unchanged.
- Eight local one-action calls replayed four retained failure frames with original
  policy and added generic guidance. Each pair retained the same history pairs;
  added text cost78tokens. Input2816/output1024, one slot/same model/temp0.
  Both variants repeated unchanged code, self-import, missing-module check and
  duplicate-ID completion respectively. No structural improvement; candidate
  not promoted. Historical schema used; this is not v23 quality acceptance.
- Zero generated code execution or tool dispatch, zero cloud calls. Model drained;
  final WindowsSandboxEnvironments and Python/llama/guest/wsb inventories empty.
  No pending process. No security setting, model, cap or architecture change.
- Modified production: agents/worker.py and conductor/inspection.py; added11
  regression cases in test_missing_import_guard.py. Updated benchmark/release/
  security documentation and byte-preserving resumable handoff. Source remains
  untracked as inherited; no commit or unrelated cleanup.
- M11 stays in_progress. Next: investigate general repair generation and duplicate
  completion-ID grammar on retained frames before another full quality trial.
  Preserve all roots/pins; no M9 repeat or implicit cloud comparisons.

## 2026-10-25 — v24 completion-check generation start

- Resumed M11; verified v23 current source and retained artifact hashes before
  edits. No pending process. Read approved M11 contract, worker/registry/protocol
  and retained v23 prompt replay. The production prompt stays worker-v9.
- Reproduced mismatch: generation permits repeated approved check IDs while
  CompletionAction rejects duplicates. General prompt guidance had no effect.
- Planned files: agents/worker.py, focused completion-check regression cases,
  and handoff/docs. Bind generated completion check IDs to the canonical unique
  set actually requested through successful broker dispatches. Independently
  validate the claim; keep strict duplicate rejection and conductor verification.
- No architecture change, larger cap, model change, cloud call or test-specific
  implementation guidance. Qualify/replay a new source cohort separately.

- Implemented worker-only binding; ten new completion tests failed before fix.
  Focused101pass in15.26s; scoped Ruff/compilation pass, offline wheel and isolated
  inspection pass. All99 packaged modules equal source. Full session77245 running.
- Read-only two-call completion replay session28315 exit0: original grammar
  repeats duplicate IDs, bound grammar returns valid completion with task.storage
  once and expected changed paths. Same prompt/inputframe/2682tokens/2816inputcap/
  1024outputcap. Source f4927e84ff21fdca1e2d80eb7c2a308c19442b52a2f968ecf8c1281a80589053.
  Model stopped. No generated tool dispatch/execution, no cloud calls.
- Native operations31649 exit1 at first preflight, root build/m24op1 retained.
  CLI start/list succeeded; runner guest ExitCode1; stop/list and ownership prove
  teardown. Underlying stderr unavailable in ordinary CLI, cause not inferred.
  Fixed retained stderr diagnostic session26167 runs separately in build/m24diag1.
  It cannot substitute for ordinary operational evidence. Source stays frozen.

## 2026-10-25 — v24 model-free validation sealed; native Application Control blocker

- Source: worker-only completion binding plus10 new regression cases and the
  existing undispatched-check assertion updated to the stronger contract.
  Model must declare the unique set actually requested through successful broker
  dispatches. Check outcome is not a pass claim; conductor verification unchanged.
- Ten before-fix failures. Focused65501 exit0:101pass/15.26s; full77245 exit0:
  971pass/one known Windows symlink privilege skip in475.71s. Scoped lint/compile,
  offline wheel and isolated inspection pass; all99 packaged modules equal source.
- Two-call read-only replay28315 exit0: original schema emits duplicate completion
  IDs; bound schema returns valid completion with task.storage once and expected
  paths. Same prompt/frame/2682tokens/model/caps. No generated action execution;
  no production prompt change, and model drained afterward. Zero cloud calls.
- Native31649 exit1 at initial preflight (build/m24op1), diagnostic26167 exit1
  (build/m24diag1) and policy57801 exit1 (build/m24policy1). Diagnostic wrapper
  reports Application Control refusal. Policy probe's fixed registry query exits
  201 (value1); ordinary CLI runner launch fails2147946951/0x800711C7 with explicit
  Application Control message. It fails before the event-count query, so no
  Code Integrity event-count evidence is claimed. Environment cause unknown.
- Runner signature status NotSigned, pinned SHA534a8997a9d2b6668e6f397613108d190
  f29d54613ed03ea343d7d87c25cfcc4 unchanged. Public certificate inventory in
  CurrentUser/My and LocalMachine/My found no code-signing cert. No private key
  used/exported; no host/guest security setting changed. No speculative bypass.
- All3 owned guests verified stopped; final native and process inventories empty.
  No pending process or v24 quality trial. Sourcef4927e84ff21fdca1e2d80eb7c2a308c
  19442b52a2f968ecf8c1281a80589053; wheel8734445cfeaf81e5426009e97f4a6e3d07419
  cb629cc4327ff145d9ec66c8de0. Archived v21/v22/v23 evidence hash-validated unchanged.
- Sealed logs/m11-v24-model-free-validation-20261025.json separately from native
  qualification; logs/m11-v24-native-blocker-evidence-20261025.json binds24 raw
  artifacts. Benchmark/release/security docs and byte-preserving handoff updated.
  Source remains untracked as inherited; no commit or unrelated cleanup.
- M11 in_progress. Native needs guest-policy-accepted signing or restored launch
  trust before fresh ordinary qualification and quality trials. Model-only repair
  generation investigation can continue without generated execution. Preserve
  all failure roots. No security relaxation, M9 repeat or implicit cloud permission.

## 2026-10-25 — trust route and repair-generation investigation resumed

- Verified current v24 source and retained artifact hashes before changes.
  M11 remains in_progress. No pending process. No production edits planned
  until supported trust options and controlled repair experiments are evaluated.
- Inspect official signing eligibility, Sandbox configuration and possible
  upstream launch-trust issue; audit Authenticode status of runner plus both
  pinned runtime images. Do not sign/upload/purchase or change security policy.
- Independently evaluate generic repair-context rendering on retained no-op and
  self-import frames with the same local model/caps, without generated execution.
  Preserve all old roots/pins. No M9 repeat or implicit cloud authorization.

## 2026-10-26 — VM/container alternatives researched; Ubuntu VM + Docker proposed

- User asked to explore and recommend an easy VM/container execution alternative.
  Inspected current protocol, verifier, profile, runtime/recovery and operations
  couplings; read official Microsoft, Docker and Podman platform/security docs.
- Read-only host inventory: Win11 Pro26200, Ryzen7900X12core/24logical,63.1GiB RAM,
  ~38.2GiB available, ~1.12TB free onD. Hypervisor present/firmware virtualization
  enabled; full Hyper-V/management disabled, WSL reports not installed. No checked
  Docker/Podman/VirtualBox/VMware/QEMU binary. WMI SLAT false with hypervisor active
  is retained as an unresolved preflight observation, not a hardware pass/fail.
- Authenticode audit: base runtime53unsigned/2valid, FastAPI57unsigned/2valid,
  runner unsigned;58distinct unsigned digests across images+runner. Host signature
  metadata is not a guest trust qualification. No source/assets/security changed.
- Recommendation: dedicated Ubuntu24.04LTS Hyper-V VM with Docker Engine, fresh
  constrained offline Linux containers perverification. Proposed4vCPU/8GiB/80GiB
  dynamic disk onD; model/conductor remain Windows. Compare Docker Desktop and
  Podman Hyper-V alternatives in docs/m11-linux-executor-options.md.
- Saved exact ARCHITECTURE DEVIATION PROPOSED record in that document. This is a
  proposal only; approved plan was not replaced. New Linux runner/images plus
  source-bound security/resource/cancellation/recovery qualification are required.
- No installation, feature/security/network change, VM start, model call or new
  production source. No tests repeated for this read-only research/documentation.
  Evidence logs/m11-executor-options-research-20261026.json; new dated checkpoint.
  M11 and release remain open; no M9 repeat or implicit cloud authorization.

## 2026-10-26 — approved Linux migration resumed after host restart

- Recovered interrupted chat authorization: user explicitly selected Ubuntu VM
  plus Docker and said Start the migration now. Existing approved amendment and
  Hyper-V -NoRestart helper retained. Original approved plan remains immutable.
- Host boot observed 2026-10-26 01:45:20 Asia/Karachi; vmms running. Prior
  feature-enable report requests restart; fresh full admin inventory is pending.
  Windows administrator prompt for read-only readiness was canceled, not retried.
- Verified Ubuntu release-20261017 SHA256SUMS detached signature using pinned
  fingerprint D2EB44626FDDC30B513D5BB71A5D6C4C7DB87C81 in isolated GPG keyring.
  Generic raw-disk tarball downloading; Azure VHD is excluded because Canonical
  explicitly excludes local Hyper-V for that specialized image.
- Planned scope: reproducible raw-disk/VHD preparation; dedicated Hyper-V/NoCloud
  provisioning; versioned Linux identity/staging, pinned SSH transport, trusted
  rootless Docker manager and constrained container policy; verifier/runtime and
  owner-fenced recovery wiring with regressions. Preserve v24 assets/evidence.
- No generated execution, model calls or host security relaxation. Migration is
  not live-qualified; no fallback to host execution and no release acceptance.

## 2026-10-26 — v25 Linux executor provisioned and live-qualified

- Timestamp: 2026-10-26T10:44:26.717082+00:00. M11 remains in_progress. Recovered the
  approved Ubuntu VM + Docker migration, verified Hyper-V after restart, and
  resumed interrupted downloads and regression. No architecture change beyond
  the approved Linux amendment; original approved-plan SHA remains unchanged.
- Provisioned VM 55bb758d-380f-416a-9245-8494931a4495, four CPUs/8GiB/80GiB dynamic VHDX. Signed
  Ubuntu release20261017 disk verified and converted with checksum-pinned QEMU;
  virtual contents compare identical. Cleared the unsupported NTFS sparse flag
  without changing disk bytes. Preserved failed disks and setup diagnostics.
- Automatic dynamic-MAC internal-switch creation failed0x800700B7. Separate
  private-switch/static-MAC host-port creation succeeded. Used the recorded
  switch ID and ownership checks; no NIC reset, existing route/security change,
  or Windows Application Control bypass. Provisioning network/seed detached.
- Fixed bootstrap package/identity read permissions, copied the OS SSH client
  byte-identically to satisfy strict no-hardlink checks, retained ProgramData
  in its credential-free environment, and bounded a small guest-clock wait to
  five seconds. Strict result timestamps and host deadline remain unchanged.
  Added meaningful SSH environment and clock-skew regression coverage.
- Production files: inherited Linux executor/config/runtime/recovery wiring;
  this turn corrected linux_executor/transport.py and manager.py. Added setup,
  update, qualification/sealing/audit helpers, fixed guest fixtures, docs and
  explicit Linux TOML. All prior roots, model and image pins remain intact.
- Final full pytest command: .venv/Scripts/python.exe -m pytest tests -q
  -p no:cacheprovider --basetemp=build/m25-clock-regression
  --junitxml=logs/m11-v25-clock-regression-20261026.xml; exit0:
  1005pass/one known symlink privilege skip in468.60s. Earlier resumed full
  regression passed1003/one skip before the two host/clock corrections.
- Scoped Ruff and compilation passed. Offline uv wheel and isolated inspection
  passed; all107 packaged Python modules match source. Broad lint exposed
  unrelated existing style debt; retained separately, without mass cleanup.
- Trusted wheel installed through pinned admin SSH, with old wheel/identity
  preserved. Final wheel SHA86e4fc60af9ff5519491d256a1798a304fc26cc2ad72283a0729de0816c65a3e; manager SHA
  2912b592bf51b11e67afecceec5ec5ca7d2e450c7b0e0e98cf517ac6259bfbaf; source SHAaa9442d68a34129c844c3add0ca2f723b269749605ffdd1c07df727b675d3891.
- scripts/qualify_linux_executor.py --root build/linux-vm/qualification-live7
  exit0: smoke/syntax/pytest/lint, isolation, denied host/outbound network,
  actual memory/process/CPU limits, output truncation, descendant timeout,
  source/policy/manager/result tampering, cancellation, recovered ownership and
  idempotent cleanup. Deliberate OOM retains environment_error classification;
  separate verified JSON confirms the expected resource denials.
- Recovery uses owner-lock release/reacquisition and a fresh adapter, plus full
  conductor restart regression. No physical host/VM power-loss test is claimed.
  Earlier failed qualification roots1–6 remain; root5 passed the smaller probe
  set, root6 failed in the new tamper helper, and root7 is the final full set.
- seal_linux_qualification.py exit0 published current source/identity/image/
  artifact bindings at build/linux-vm/qualification.json after package and full
  regression verification. audit_linux_executor.py exit0: health and production
  environment selection pass, no workload containers, benchmark gate closed.
- Dedicated VM intentionally remains running; no pending exec, model or cloud
  process. Zero generated benchmark execution, zero model/cloud calls. Sealed
  logs/m11-linux-migration-v25-20261026.json; checkpoint retains historical raw
  log/build artifact hash verification. No implementation commit/cleanup.
- Exact next action: Migrate the Linux benchmark prerequisite and source/settings-bound operational-evidence adapters. Keep the explicit Linux benchmark block until fresh fixed prerequisites and raw Linux lifecycle evidence are independently revalidated; add regressions. Qualify the resulting source/wheel as a new cohort before any quality trial. Preserve all prior roots, pins and VM/image identity. No Windows trust bypass, M9 repetition, or implicit cloud authorization.

## 2026-10-26 — v26 Linux benchmark adapter migration started

- Timestamp: 2026-10-26T10:49:49.886722+00:00. M11 remains in_progress.
- Verified v25 implementation and every checkpoint artifact hash before edits; no pending Python/model process.
- Read approved M11 and Linux amendment, benchmark preflight/harness/operations, qualification producers and regression contracts.
- Planned files: benchmarks/preflight.py, harness.py, operations.py and new linux_operations.py; Linux operational collector, focused regressions, docs and handoff.
- Preserve the source/identity/operation/settings gates. Fresh fixed Linux prerequisites and raw lifecycle evidence must pass before benchmark use. No architecture deviation or cloud call.

- Adapter review found an additional release blocker: the Linux backend left sandbox_cold_start_ms unavailable, which would keep comparable measurement coverage closed. Add a request-bound trusted metrics read with actual Docker creation-to-start timing; keep check results and failure classifications unchanged. Full regression already running is superseded by this additional source change and will be repeated.

- V26 final full regression passed 1,045 tests / one known skip in 487.18 seconds; all 108 modules match the wheel. Fresh execution probes and three benchmark prerequisite probes passed. Operations regression passed 94 tests in 116.49 seconds; independent evidence validation and final idle audit passed. One local expense diagnostic is now running in session 12931, root build/m26diag1, model PID 22152. Source/settings frozen; no cloud calls. Running checkpoint: logs/m11-v26-running-20261026.json.

## 2026-10-26 — v26 Linux benchmark adapters qualified

- Timestamp: 2026-10-26T11:19:04.488395+00:00. M11 remains in_progress. Migrated
  benchmark/preflight.py and harness.py to the selected Linux verifier and
  implemented independent raw-evidence validation in linux_operations.py.
  operations.py routes explicitly by backend; Windows records cannot attest
  Linux trials. linux_executor/contracts.py checks the current pointer's
  source/settings/VM identity and complete artifact hashes before model use.
- Fixed protected dependency fixtures for all three catalog projects are
  revalidated before every trial. A duplicated project probe cannot stand in
  for another import set. Canonical task IDs/contracts remain unchanged.
- Linux manager/backend now retain request-bound Docker creation-to-start
  timing, summed across fresh containers in each verification batch. Missing,
  mismatched, boolean, negative or excessive durations fail closed. Container
  timings describe an already running VM; they are not Windows VM boot times.
- Focused regression: 121 passed, exit 0. Final full regression: 1045
  passed, 1 known physical-symlink skip, 487.164 seconds,
  exit 0. The first full run was stopped after the additional timing blocker
  was found; its partial log is retained and does not count as qualification.
- Scoped Ruff, compilation, offline wheel and isolated inspection passed.
  All 108 packaged modules equal current source. Source
  db6366262cc212ab23332cff4e2f6407b775e6e0f3b365f4e17cbfa437aff1be; wheel 218b0e39e96f9bc9ace129b6a181be6f93bb3f7f6d4b602923323e4a7f900b58. Old wheel/identity and all v25 roots
  remain preserved. VM/image allocations and security policy are unchanged.
- Fresh execution qualification root build/linux-vm/q26-2 passed all live
  probes, including isolation/resources/tamper/cancellation/recovered ownership.
  Sealed only after final full regression. Earlier q26-1 is a superseded source
  cohort and cannot be reused as current evidence.
- scripts/qualify_linux_benchmarks.py --root build/m26op1 --probe-root
  build/linux-vm/q26-2 --config docs/linux-executor.toml --timeout-seconds 900
  exited 0: fresh compileall/pytest/Ruff/import probes for expense_cli,
  url_shortener and job_service; conductor/control/recovery regression; raw
  request/mailbox/ownership/lifecycle/startup metrics independently verified.
  Published build/linux-vm/benchmark-qualification.json for the exact settings.
- Audit exit 0: management health, production environment selection and Linux
  benchmark admission passed; no containers remain. VM intentionally running.
  Qualification used no inference or cloud calls. No architecture deviation,
  Windows trust bypass, M9 repeat, unrelated cleanup or implementation commit.
- Quality diagnostic: D:\003-Work\007-Agentic_Handler\build\m26diag1.
  The diagnostic outcome is retained separately from infrastructure success;
  no representative acceptance, complete comparison matrix or release claim.
- Local diagnostic result: one of five tasks integrated; amounts/storage/summary
  blocked and CLI pending, project paused. 42 local calls, 10 attempts, 7 check
  failures and one integration failure; all required measurements present.
  Recorded startup totals 1,977 ms across generated checks. All 13 owned runs
  stopped, no local model remains, and supervisor/cloud calls are zero. The
  diagnostic harness exit 1 denotes the open release gate; its trial completed.
- Sealed logs/m11-v26-qualification-20261026.json; raw command logs and artifact
  hashes are referenced by the checkpoint. Exact next action: Inspect the retained v26 local diagnostic report and worker/check evidence; resolve any general quality blocker without injecting protected implementations, raising caps or changing model/security pins. Qualify any source change as a new cohort before more trials. Representative project acceptance and the comparison matrix remain required. Preserve every prior root; no M9 repeat or implicit cloud authorization.

- Final process collection: superseded regression session 33695 exited -1 after its scoped termination (partial failures were observed while source was changing; it is not qualification evidence). Final regression session 29509 and operational session 57652 exited 0; diagnostic session 12931 exited 1 solely for the open release gate, with its trial recorded complete/acceptance false. All source/checkpoint/executor/operational artifact pins revalidated. No Python, model, download process or workload container remains; only the intentional dedicated VM.


## M11 v27 required inspection pagination - in_progress

Inspected v26 immutable worker audits, failure feedback, M11 plan and Linux setup. Storage inherited 1091-byte source but required read returned only 1024 bytes and unlocked mutation. General fix: source-bound byte pagination for existing read_file, require full bounded inspection before mutation, preserve per-read/turn/token caps. No benchmark solution or security/model change. Other failures: repeated unchanged amount patch, rejected test-copy self-import, and reviewer-disabled terminal stage. Planned source files: tools/contracts.py, tools/executor.py, agents/worker.py, agents/prompts.py; tests/m11/test_required_inspection.py plus focused pagination tests. Requalify a fresh v27 wheel/source/VM cohort before more trials. Preserve v26 checkpoint and all roots.

V27 continuation: full regression returned 1058 passed, one known skip, one compact-prompt budget failure (3089 bytes exceeds unchanged 3000-byte contract). Preserved failed log/XML. Shortened policy wording without changing inspection semantics or limits; rerun full regression and build/install/requalify current source in fresh q27-2 before operational qualification and diagnostic. No model/cloud calls yet.


## V27 qualification complete; M11 in_progress (2026-10-26T18:30:19.847902+00:00)

Full 1059 passed/1 known skip in 483.643s, exit0. Focused144pass exit0; scoped lint/compile/offline wheel/isolated inspection exit0. All 108 packaged modules match source aa2f819e06c050b046f436a046b094ebb479893462ff20b4a2b4f6beae961505. Fresh q27-2 live probes, execution seal, m27op1 fixed dependency/operational regression and post-trial audit passed. Source/model/image/security caps preserved. Diagnostic m27diag1: 0/5 integrated; acceptance False; harness exit1 for open release gate. 20 owned runs stopped; no model/cloud process remains. VM intentionally running. No representative-success or rate claim. Artifacts/hashes in checkpoint. Initial focused command had nonexistent test path (exit1, no tests); two offline build attempts used the wrong dependency/cache selection (exit2); successful run used the existing .cache/uv. Initial lint found preexisting import issues in the touched contract module; fixed and revalidated before the qualified wheel/full run. The initial full regression failed the unchanged 3000-byte prompt budget; shortened wording and rebuilt/requalified q27-2. VM was off on continuation; verified its ID/disk and resumed it. Early SSH retries failed during startup; the subsequent pinned install and qualification passed. All earlier logs retained.
Exact next action: Trace the retained v27 post-check completion and reviewer-disabled handling: four attempts reported local reviewer unavailable and eight WorkerLimitError. Inspect bounded action sequences and compaction before addressing demonstrated general blockers. Pagination closes incomplete inspection but does not establish representative quality. Qualify any source change as a fresh cohort before more trials. Representative project acceptance and the comparison matrix remain open. Preserve all prior roots; no M9 repeat, protected implementation injection, cap increases or implicit cloud authorization.

## M11 v28 source-bound finish step — in_progress
Inspected approved M11/Linux amendment, v27 immutable feedback/audit/checkpoint, worker/schema/compaction and conductor reviewer stage. Three initial amounts/summary/export attempts repeated passing checks three times on unchanged source; two later attempts observed after passing checks; storage/summary repairs also retain implementation failures. Four reviewer-unavailable failures are the disabled review-repair stage, not post-pass review rejection. Planned edits: agents/worker.py and prompts.py version, conductor/service.py required checks wiring; tests/m11/test_worker_finish.py plus qualification seal/inspection evidence helpers, docs and handoff. Add opt-in current-source completion-only schema after all required and requested checks pass, independently enforce action, preserve mandatory inspection, caps and conductor verification. No reviewer bypass, protected code injection, pin change or cloud call.

V28 validation: focused100 passed exit0 in101.16s; conductor frozen/integration regressions3 passed exit0 in10.37s. Scoped Ruff/compilation/offline wheel/isolated package inspection passed. Full regression1078 passed/one known skip in494.18s, exit0. All108 packaged modules match current source132954c5aa6381a9fc5dbeb981306ef7efdaa48365db696223be1b9531bde668. Guest wheel updated through pinned SSH; q28-1 full live probes passed and sealed. Operational m28op1 running session7549; source/settings frozen. Zero inference/cloud calls during qualification.


## V28 qualification complete; M11 in_progress (2026-10-26T19:27:07.177244+00:00)

Full 1078 passed/1 known skip in 494.174s, exit0. Focused100pass and conductor3pass; scoped Ruff, compilation, offline wheel and isolated package inspection passed. All 108 modules match current source 132954c5aa6381a9fc5dbeb981306ef7efdaa48365db696223be1b9531bde668. Fresh q28-1 live isolation/resource/tamper/cancellation/recovery probes and m28op1 prerequisites and operational regression passed. Diagnostic m28diag1 integrated 2/5; acceptance False, 8 attempts, 44 local calls. No cloud calls. 12 owned verification runs stopped; final live audit and process inventory passed. VM intentionally running. Original plan and model/security pins preserved. Immutable evidence and artifact hashes retained in the V28 checkpoint.
Exact next action: Inspect V28 amounts repeated unchanged patches after failing checks and storage unavailable-import/policy-rejection/read loops. Both successful tasks completed immediately after passing checks; preserve the validated finish step. Address only demonstrated general quality blockers. The finish step and infrastructure qualification do not establish reproducible representative acceptance or the complete comparison matrix. Qualify any source change as a fresh cohort before further trials. Preserve prior roots and all model/security pins; no protected implementation injection, cap increase, M9 repeat or implicit cloud authorization.
