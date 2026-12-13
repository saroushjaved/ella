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

## Current handoff (2026-10-27, V28 worker finish qualified)

Read logs/m11-checkpoint-2026-10-26.json and docs/m11-v28-linux-diagnostic.md.
M11 in progress. Full regression: 1078 passed, 1 known skip.
Source: 132954c5aa6381a9fc5dbeb981306ef7efdaa48365db696223be1b9531bde668. Wheel: 58581f3667267e40e5da63dab92d5da0187c5da5de554e0b6450bcbe723c3544.
Execution q28-1 and operations m28op1 qualified. Diagnostic m28diag1: 2/5 tasks integrated; acceptance False. No cloud calls.
Inspect V28 amounts repeated unchanged patches after failing checks and storage unavailable-import/policy-rejection/read loops. Both successful tasks completed immediately after passing checks; preserve the validated finish step. Address only demonstrated general quality blockers. The finish step and infrastructure qualification do not establish reproducible representative acceptance or the complete comparison matrix. Qualify any source change as a fresh cohort before further trials. Preserve prior roots and all model/security pins; no protected implementation injection, cap increase, M9 repeat or implicit cloud authorization.

## Earlier handoff (2026-10-27, V28 operational qualification running)

Read logs/m11-checkpoint-2026-10-26.json. Source/settings frozen. Full regression1078pass/one known skip. q28-1 live probes sealed. Collect operations session7549/build/m28op1; on pass run one local expense diagnostic m28diag1 timeout900/worker1/reviewer-disabled/supervisor-disabled with Linux settings. Audit and record. No cloud calls or source/pin/cap changes.

## Earlier handoff (2026-10-26, v27 inspection qualified)

Read logs/m11-checkpoint-2026-10-26.json and docs/m11-v27-inspection-pagination.md.
M11 in progress. Full regression: 1059 passed, 1 known skip.
Source: aa2f819e06c050b046f436a046b094ebb479893462ff20b4a2b4f6beae961505.
Wheel: 204736868ad8cc96c7b593ba75441bb06a4694051b903589ce118c0fbc7c95c1.
Execution q27-2 and operations m27op1 qualified. Local diagnostic m27diag1:
0/5 tasks integrated; acceptance False. No cloud calls.
Trace the retained v27 post-check completion and reviewer-disabled handling: four attempts reported local reviewer unavailable and eight WorkerLimitError. Inspect bounded action sequences and compaction before addressing demonstrated general blockers. Pagination closes incomplete inspection but does not establish representative quality. Qualify any source change as a fresh cohort before more trials. Representative project acceptance and the comparison matrix remain open. Preserve all prior roots; no M9 repeat, protected implementation injection, cap increases or implicit cloud authorization.

## Earlier handoff (2026-10-26, v27 qualification running)

Read logs/m11-checkpoint-2026-10-26.json.
Collect full regression session54128. On pass seal q27-1 and qualify fresh operations root m27op1. Then run one local diagnostic m27diag1 with existing Linux settings/timeout900/worker1/reviewer-disabled/supervisor-disabled. Audit and record; no cloud calls or M9 repeat.

## Earlier handoff (2026-10-26, Linux benchmark adapters qualified)

Read logs/m11-checkpoint-2026-10-26.json and docs/setup-linux-executor.md.
M11 in progress. Full regression: 1045 passed, 1 known skip.
All 108 packaged modules match source.
Source: db6366262cc212ab23332cff4e2f6407b775e6e0f3b365f4e17cbfa437aff1be.
Wheel: 218b0e39e96f9bc9ace129b6a181be6f93bb3f7f6d4b602923323e4a7f900b58.
Linux execution and benchmark operational gates pass. Settings use Linux
config and timeout 900 seconds. Evidence: build/m26op1/qualification.json.
The VM remains running; no workload container or model process remains.
Inspect the retained v26 local diagnostic report and worker/check evidence; resolve any general quality blocker without injecting protected implementations, raising caps or changing model/security pins. Qualify any source change as a new cohort before more trials. Representative project acceptance and the comparison matrix remain required. Preserve every prior root; no M9 repeat or implicit cloud authorization.

## Earlier handoff (2026-10-26, v26 diagnostic running)

Read logs/m11-checkpoint-2026-10-26.json.
Monitor session12931 / logs/m11-v26-expense-diagnostic-20261026.log and retained build/m26diag1 state. One local expense diagnostic is running with timeout900, one worker, reviewer/supervisor disabled. Do not start another trial or modify source. After drain, audit the VM/model inventory and seal v26 checkpoint using scripts/record_linux_benchmark_qualification.py --trial-root build/m26diag1. Preserve all roots; no M9 repeat or cloud authorization.

## Earlier handoff (2026-10-26, Linux execution qualified)

Read logs/m11-checkpoint-2026-10-26.json and docs/setup-linux-executor.md.
M11 in_progress. Ubuntu Hyper-V VM/rootless Docker backend now live-qualified.
Full1005pass/one known skip; inspected wheel107modules equals source.
Sourceaa9442d68a34129c844c3add0ca2f723b269749605ffdd1c07df727b675d3891.
Wheel86e4fc60af9ff5519491d256a1798a304fc26cc2ad72283a0729de0816c65a3e.
Current attestation build/linux-vm/qualification.json; fixed full probe root7.
VM intentionally running, provisioning NIC/seed detached; no containers,
model/cloud calls or pending exec. Historical Windows trust blocker retained.
Migrate the Linux benchmark prerequisite and source/settings-bound operational-evidence adapters. Keep the explicit Linux benchmark block until fresh fixed prerequisites and raw Linux lifecycle evidence are independently revalidated; add regressions. Qualify the resulting source/wheel as a new cohort before any quality trial. Preserve all prior roots, pins and VM/image identity. No Windows trust bypass, M9 repetition, or implicit cloud authorization.

## Earlier handoff (2026-10-26, Linux VM/container proposal)

M11 in progress. Latest checkpoint logs/m11-checkpoint-2026-10-26.json.
User requested exploration of VM/container alternatives; recommendation is
dedicated Ubuntu24.04LTS Hyper-V VM + Docker Engine with fresh isolated Linux
containers percheck. Keep Windows conductor/Git/MCP/model unchanged.
Read docs/m11-linux-executor-options.md for comparison, inspected host capacity,
new-backend scope, staged qualification and exact deviation proposal.
No install, feature/security/network change, VM launch or production edit.
The approved architecture is not yet amended by this researched proposal.
Host Win11Pro/Ryzen7900X/63.1GiB RAM/~1.12TB freeD; full Hyper-V disabled,
WSL absent, no checked engine installed. Validate hardware preflight including
WMI SLAT observation. Proposed4vCPU/8GiB/80GiB diskD, no GPU passthrough.
V24 source f4927e84ff21fdca1e2d80eb7c2a308c19442b52a2f968ecf8c1281a80589053
unchanged,971pass/one known skip. Windows native remains blocked; no Linux
qualification or new quality result exists. If selected, implement/provision
new Linux backend and qualify isolation/resources/cancellation/recovery before
comparisons. Preserve all prior roots and pins; no implicit cloud authorization.

## Earlier handoff (2026-10-25, v24 model-free pass; native trust blocked)

M11 in progress. Read logs/m11-checkpoint-2026-10-25.json,
docs/m11-v24-completion-checks.md and sealed model-free/native-blocker evidence.
Completion check IDs bind to unique actual broker requests; strict duplicate and
independent declaration validation remain. Full971pass/one known skip in475.71s,
focused101, lint/compile, offline wheel/inspection; all99 packaged modules match.
Source f4927e84ff21fdca1e2d80eb7c2a308c19442b52a2f968ecf8c1281a80589053;
wheel8734445cfeaf81e5426009e97f4a6e3d07419cb629cc4327ff145d9ec66c8de0.
Controlled two-call replay passes bound completion while original duplicates IDs.
Prompt/inputframe/2682tokens/model/caps unchanged; no generated action execution.
Native preflight failed in build/m24op1. Fixed stderr diagnostic build/m24diag1
reports Application Control launch refusal. Read-only build/m24policy1 observes
SAC registry value1 and ordinary runner CLI0x800711C7 with explicit same refusal.
Runner remains unsigned/hash-pinned; no signing certificates in checked stores.
Need guest-policy-accepted signing or restored launch trust, then fresh ordinary
qualification. Do not reuse v23 evidence for this source or weaken security.
All3 owned guests stopped. Full77245/replay28315/focused65501 exited0; native31649/
diagnostic26167/policy57801 exited1 as retained failures. No pending process,
model or v24 quality repetition. Zero cloud calls. Production prompt worker-v9.
General repair-generation work can continue without generated execution while
trust is unresolved. No M9 repeat or implicit cloud authorization; release open.

## Earlier handoff (2026-10-25, v22 qualification)

M11 in progress. Read logs/m11-checkpoint-2026-10-25.json and
docs/m11-v21-expense-diagnosis.md. The v21 expense trial completed unsuccessfully:
one task integrated, three blocked, CLI pending. All14 guest ownership records
stopped, model exited, zero cloud calls. Source-pinned evidence is retained in
logs/m11-v21-live-final-evidence-20261025.json; never relabel it as v22 evidence.

V22 fixes an observed exporter bug: integration_failures counted nonexistent
aborted/failed states instead of rejected. Five durable SQLite/report cases
cover all integration states. Focused83/lint/compile and offline wheel/isolated
inspection pass. Source8bafa8eecc0aa1ba672b0981fccc686782e0ea87e5165233dde1ddbecf5e6c88.
Full regression session3943 exited0:950passed/one known symlink skip. Both-image
operations session15053 exited0, including61 conductor control/recovery tests.
Sealed logs/m11-v22-qualification-20261025.json validates raw evidence and all99
packaged Python modules. No pending process; final native inventory is empty.
No v22 model trial started. Investigate generic local repair reliability from
retained v21 failure classes before more comparisons. Preserve guards, roots,
caps and source bindings. No M9 repeat or implicit cloud authorization.

## Earlier handoff (2026-10-25, v21 trial launch)

M11 in progress. Read logs/m11-checkpoint-2026-10-25.json and
logs/m11-v21-qualification-20261025.json. Retained full regression completed:
945 passed/one known symlink skip. Both-image operational qualification passes
raw evidence/source/settings validation. Source and all99 wheel modules match.
No production source edits or security changes. Earlier process handles expired;
their complete JUnit/logs establish success, original exit codes unavailable.

Fresh one-worker reviewer-enabled cloud-disabled expense trial RUNNING session35024,
root build/m21live1, log logs/m11-v21-live-20261025.log. Collect it before editing
source or starting comparisons. Existing operations evidence supplied. Preserve
all prior roots/pins. M9 smoke and cloud comparisons are not authorized. M11 and
the release gate remain open until representative and matrix evidence pass.

## Historical handoff (2026-10-24)

M0-M10 complete; M11 in progress. Read docs/m11-stall-audit.md and
logs/m11-checkpoint-2026-10-24.json. The prior signing blocker is historical:
fresh guest SAC2, unchanged qualified runner passes compileall/pytest/Ruff.
No Windows security setting was changed; native probe session63094 exited0.

V21 adds fixed native readiness before model/project work and stops the suite on
native prerequisite failure. Quality comparison completion is separate from
release: full comparable matrix, three successful repetitions in a configuration
for each project, and source/settings-bound operational qualification required.
No fabricated per-quality-trial cancellation/recovery fields. The producer is
scripts/qualify_m11_operations.py; raw lifecycle and regression evidence validated.

Full regression session80210 and native operations session98641 were started;
consult checkpoint/logs for latest results before any new process. Wheel offline
build and isolated inspection passed. Do not edit production source during these
qualification/live runs. Last complete earlier regression remains v20 (927 pass,
one known skip). V21 focused run initially47pass/1tamper-handler failure; corrected
affected15cases pass. Full suite will establish the new qualified source.

Next: collect validation, seal current source/package/operations evidence, then
fresh one-worker reviewer-enabled cloud-disabled expense trial. Preserve all prior
roots and pins. Do not rerun M9 smoke or silently authorize cloud comparisons.
Do not mark M11 complete before remaining gates pass. Preserve historical bytes.

## Historical M11 handoff (2026-10-11; latest progress supersedes it)

M0–M10 are complete. M11 is in progress; no later milestone is started.
The approved plan is unchanged (SHA-256
`A45E8FFB31131B0F12606A233CECC54937E5C647011C96A0217896DEFB78E302`).
MCP control, frozen benchmark harness, telemetry, qualified FastAPI image,
source-bound repair/reviewer feedback and bounded local context are implemented.
The last v6 live run timed out with PAUSED state, zero accepted tasks and zero
cloud calls; all owned model/Sandbox processes drained. Completed failures remain
intact. A longer-root setup failure left a RUNNING project without processes;
that diagnostic remains open and must not be silently reset.

Worker-v7 now deterministically requires bounded prefix reads of existing files
explicitly named in approved pytest checks before patching/checking/completion.
Paths come from the pinned snapshot and trusted argv. Provider bypasses fail
before effects, failed reads keep the gate closed, and the original broker tools
return after successful inspection. read_file verifies a complete pinned file
before returning a bounded excerpt. This is an implementation repair; no
architecture deviation, new dependency or cloud call.

Inspection/conductor integration: **15 passed**; preceding broker/worker/feedback
suite **134 passed** before the final integration case. Scoped Ruff and compileall
pass. The fresh v7 development wheel built offline and passed isolated inspection.
Full v7 regression passed: **862 passed, one known symlink privilege skip**,
logs/m11-regression-v7.{log,xml}. Fresh cloud-disabled live diagnostic is running
in build/m11-v7 (session57480); collect it before editing production source.
Earlier full847pass/one known skip belongs to the pre-v6 source pin, not v7.
Successful representative acceptance, matrix comparisons, per-trial cancellation/
recovery and final release packaging remain unfinished.

Read [progress](progress.md) for command history and
[latest machine checkpoint](logs/m11-checkpoint-2026-10-11.json) for source/wheel
hashes, pending processes and the exact next action. Read
[operations](docs/operations.md) for the actual CLI workflow.

M10 supplies conductor-owned command operations over authenticated current-user
Windows named pipes, durable operation IDs/version checks, frozen task plans,
bounded status/failure reports, immutable JSON reports and safe restart recovery.
Resume validates worktree/source/candidate/publication provenance before model
loading, reconciles safe publication windows and refuses ambiguous refs,
Sandbox ownership or supervisor billing. Pause/cancel receipts complete after
prior work drains. A final queued-stop fix settles receipts without loading a
runtime when cancellation/shutdown arrives before the job starts.

Validation: full regression **671 passed, 1 known Windows symlink privilege
skip**; final M10 suite **242 passed** after the queued-stop fix. Scoped Ruff,
compileall, offline wheel build/inspection and packaged CLI help passed.
Full regression was collected before that final fix; the complete M10 suite
was rerun afterward. Acceptance hashes are in
`logs/m10-acceptance-2026-10-10.json`. Final wheel:
`build/m10-wheel-final-2026-10-10/localforge-0.1.0.dev0-py3-none-any.whl`,
SHA-256 `7910816580D0CC185CBDDFE64523092BEDE2EDECE8E388E9439C820E72D4C1AB`.
No live model, Sandbox or supervisor call was made for M10 validation.
The single authorized M9 live smoke must not be repeated.

Known limits: exceptional supervisor decisions remain source-bound advisory
artifacts for operator review; UNKNOWN billing has no blind reset command;
orphan model processes require identity-based operator resolution; retained
artifacts have no recursive cleanup command. Earlier milestone files retain
52 broad import/unused-import lint warnings; M10 scoped checks pass. The
source tree remains untracked from prior milestones; no commit was made.

Latest completed M11 full regression: 799 passed, one known symlink skip; subsequent
existing-directory and write-scope generation constraints passed 88 focused tests.
The broker now derives generation choices from verified workspace files/directories,
task check IDs, write scopes and exact writable preimages. All calls still undergo
independent broker validation. Final regression/package refresh is pending.
Exact next action: read the newest progress entry and collect retained processes;
qualify the prepared guest image and validate a fresh local diagnostic with the
latest grammar before scheduling comparisons. Preserve complete failures, canonical
IDs, fixed context/slot limits and Sandbox/scoped/hash policies. Do not repeat M9 smoke.

## Historical M9 handoff (2026-10-01; superseded above)

M0â€“M8 are complete. M6 passed real Windows Sandbox smoke, security, resource,
and tamper qualification on 2026-09-23. M7's scripted provider + fake Sandbox
vertical slice created a Python CLI and test, verified them through M6,
integrated the candidate through M3, and returned a typed report. The latest
full regression passed `367 passed, 1 skipped`. Store Sandbox 0.8.107.0
provides the `wsb.exe` app alias; the pinned offline Python/Ruff runtime is
at `build/m6-runtime`.

A live security probe proved a guest ACL did not protect a writable host-mapped
mailbox. The approved M6 design was repaired: generated checks run before the
host mailbox is mapped; the runner seals its result in the guest, then a
hash-pinned exporter copies it after all check jobs stop. This is the sole M6
architecture deviation. Read [`progress.md`](progress.md) for exact run IDs,
build/test commands, artifact hashes, process audit, and the next action.
M8 built pinned llama.cpp with CUDA 12.8.93 for architecture 120, verified the
pinned Qwen artifact, passed one/two-slot structured smoke and streaming
measurements, and completed 30/30 real-model tasks through Windows Sandbox and
Git integration with zero provider errors or Astra calls. One slot remains the
default because two slots did not demonstrate the required promotion benefit.
Read `docs/models.md` and `progress.md` for exact measurements and hashes.

M9 is `complete`. The user clarified that exceptional supervision must
consume their ChatGPT Plus/Codex allowance. The approved Responses API adapter
remains optional and explicitly selected; `codex_subscription` is now the
configured default. This architecture deviation is recorded in `progress.md`.
The subscription adapter uses the saved ChatGPT login, strips API credentials
from its child environment, tracks zero metered API cost plus token/call usage,
preserves UNKNOWN outcomes, and fences further project calls after an overrun.

The original tool-isolation blocker was caused by Astra model metadata forcing
code mode and multi-agent v2 despite disabled feature flags. A hash-pinned
supervisor model catalog now selects direct mode and clears host-tool metadata.
The exact CLI executable hashes are allowlisted. Fake-response probes against
desktop Codex 0.159.0 and standalone 0.156.1 showed code, shell, patch, and
agent-spawn tool calls rejected before host execution. The remaining advertised
input tool is unavailable in the noninteractive default mode. The executable
and catalog are checked again before each real send. A CLI update fails closed
until the new binary is requalified. This is an implementation repair within
the existing no-host-tools architecture.
The CLI also offers no request-level output-token ceiling; subscription token
limits are checked after each run, while call, packet, timeout, output-byte,
and UNKNOWN fences are deterministic.

On 2026-10-01, focused M9 validation passed 65 tests; full regression passed
432 tests with the one known host-token physical symlink skip. Scoped Ruff,
compileall, and wheel packaging passed. The one authorized live Astra smoke
then passed through ChatGPT login: response
`01a0f430-2ad5-7bd1-8c25-8c7bf0800906`, decision `require_human`, 2,593
input and 193 output tokens, one settled `chatgpt` ledger call. Evidence is
`logs/m9-live-smoke.json` (SHA-256
`8DBE4D861F2FCB56B9B9F8D88D167B0163010F4B95B3EBFF93A83B5CFFF8316A`).
No second smoke call is authorized or needed.

Exact next action: start M10 only in the next implementation turn. Reread the
approved M10 objective, acceptance, validation, and exclusions; inspect the
current CLI and conductor/recovery interfaces. Implement CLI, status/reporting,
and safe restart recovery one M10 step at a time. M10 must refuse ambiguous
publication or billing states. See `progress.md` for the exact M9 commands,
logs, hashes, and process audit.

## M0 execution contract

Objective: establish a reproducible native-Windows toolchain and a read-only prerequisite doctor.

Primary files (plus minimal package entrypoints, test/build plumbing, and evidence needed to validate M0):

```text
pyproject.toml
uv.lock
src/localforge/doctor.py
scripts/install-check.ps1
docs/setup-windows.md
```

M0 must check, without silently installing or bypassing anything:

- Python 3.12 x64;
- `uv` and the project environment;
- Git;
- `rg`;
- MSVC and CUDA prerequisites for the later llama.cpp build;
- .NET SDK for the fixed Sandbox guest runner;
- Windows Sandbox feature, virtualization capability, and `wsb` availability;
- NVIDIA GPU, driver, total/free VRAM, and `nvidia-smi` health.

M0 validation:

```powershell
py -3.12 --version
uv --version
git --version
rg --version
dotnet --info
nvidia-smi
python -m localforge doctor
```

M0 acceptance:

- `python -m localforge doctor` emits structured checks with `pass`, `warn`, or `block` states.
- Missing prerequisites are actionable and never trigger an unsafe fallback.
- Hardware facts are captured with timestamp and raw command output reference.
- No model, Astra call, Sandbox execution, Git worktree, or project code is introduced.

M0 must not implement the scheduler, inference loop, Astra client, MCP server, arbitrary shell execution, or automatic prerequisite installation.

## Resume procedure

The next session should:

1. Read `docs/localforge-approved-plan.md`, `implementation.md`, and `progress.md`.
2. Check the current Git status and pending processes.
3. Verify the last completed milestone's recorded acceptance results instead of rerunning unrelated work.
4. Perform the exact next action recorded in `progress.md`.
5. Preserve the approved LocalForge interfaces and architecture.

Do not delete or rewrite historical progress entries. Append a new dated entry when a milestone advances or a blocker changes.

## Required progress entry fields

Each meaningful entry must include:

```text
timestamp
milestone
status
files created/modified
behavior implemented
commands executed
exit codes and result
log/artifact paths and hashes
pending processes
deviations
known issues
exact next action
```

## Scope guard

The approved plan is LocalForge. A later request to build a different product is a
scope replacement: identify that product's approved plan and repository before
coding it. The architecture-deviation template applies only to changes within
LocalForge.

## Plan recovery after M0

Completed 2026-09-16. The full approved 70,090-character planning response was
recovered from the archived task transcript and restored byte-for-text into
`docs/localforge-approved-plan.md`. Its SHA-256 at recovery was
`A45E8FFB31131B0F12606A233CECC54937E5C647011C96A0217896DEFB78E302`.
M1 and later work must use that complete document, not the former summary.
