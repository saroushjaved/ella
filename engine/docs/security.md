# LocalForge security model and qualification

M11 is in progress. The [approved Linux migration](localforge-linux-execution-amendment.md) now has a [live-qualified Ubuntu VM/rootless Docker backend](setup-linux-executor.md). V26 adds Linux benchmark prerequisite/operational adapters and request-bound startup measurements; full regression passes 1,045 tests with one known symlink privilege skip. Benchmark admission requires current source/settings/VM-bound raw operational evidence and fresh per-trial dependency checks. Representative acceptance and the full comparable matrix remain separate gates. Historical Windows qualification and its Application Control blocker remain recorded below; no security setting was relaxed. This is not a release approval.

## Assets and trust boundaries

LocalForge protects project source and Git history; SQLite state and audit records; model files; supervisor credentials; protected acceptance manifests and policy; and unrelated host files and services. Repository text, model responses, generated code, check output, and supervisor decisions are untrusted data. The conductor and its validated policy own state transitions. Newly configured Linux projects use constrained containers inside the dedicated VM; historical Windows projects retain Windows Sandbox. The optional supervisor receives only bounded, redacted packets. These boundaries follow the [approved plan](localforge-approved-plan.md#20-sandboxsecurity-design) and [Linux amendment](localforge-linux-execution-amendment.md).

| Component | Authority and restriction |
| --- | --- |
| CLI and MCP clients | Send bounded operations over an authenticated current-user named pipe. They do not own SQLite, Git, model processes, or Sandbox instances. The MCP child exposes nine control tools; it offers no host shell, filesystem resources, sampling, or direct database access. |
| Conductor | Holds the sole state-root owner lock, validates operation IDs and project versions, and owns scheduling, persistence, repository operations, and guest/model lifetimes. |
| Local model, planner, worker, reviewer | Produce proposals and typed actions. Broker schemas, approved check IDs, write scopes, source hashes, and attempt/session fences determine which actions can take effect. Model text cannot grant itself new tools or authority. |
| Generated project and checks | Run in the selected qualified Linux VM/container or historical Windows Sandbox backend, from a Git-free exchange snapshot and protected check inputs. No generated-code host fallback is permitted. |
| Supervisor | Is disabled by default. Exceptional, budgeted requests produce source-bound advisory decisions; they cannot mark checks successful, publish a ref, execute tools, or silently replan. |

For client behavior, retry semantics, and operator commands, see [operations](operations.md#resume-and-ambiguous-outcomes) and [MCP stdio](benchmarks.md#mcp-stdio).

## Enforcement at each boundary

### Source, tools, and state

- The planner's DAG, task scopes, and protected checks are validated before acceptance. Workers select a named action, then the typed tool broker validates its closed argument schema and current source/attempt bindings before executing it. Patch and check requests remain subject to independent broker validation; a model-provided path or command does not expand scope.
- Path policy rejects traversal, absolute and drive-relative paths, UNC paths, links and reparse points, alternate data streams, reserved names, case aliases, metadata paths, and paths outside registered roots. A task's allowed write scope and exact writable preimage further restrict mutation. The approved rules are listed in the [security design](localforge-approved-plan.md#20-sandboxsecurity-design).
- Repository content and tool/check output are framed as untrusted data in model context. The current worker additionally requires bounded reads of existing Python files named by trusted pytest checks before patching, checking, or completing. Failed or stale reads keep that gate closed. Private model exchanges and complete check artifacts stay in conductor-owned state; MCP and public benchmark summaries expose bounded safe references and counters instead.
- SQLite writes belong to the conductor, Git invocation to the repository manager, and generated-code execution to the Sandbox backend. An accepted CLI or MCP request means work is queued, not verified or integrated.

### Guest execution

The qualified Windows Sandbox configuration disables networking and unnecessary device sharing, maps only per-run inputs during execution, and does not map host `.git`, home, credentials, the state database, or the artifact store. The host seals a nonce-bound request and hash-pinned runner. The runner copies inputs into a guest-private tree, starts fixed checks as a restricted user under a Windows Job Object, and captures bounded output. After checks stop, a separate export step writes a sealed result mailbox. The host verifies request identity, source/policy/runtime and runner hashes, output hashes, and completion evidence before accepting a result. See the [M6 procedure](m6-sandbox-testing.md) for the exact staging and live probes.

The original M6 image passed live smoke, isolation, resource, and tamper probes. A separate offline FastAPI image later passed its API/security, resource, and eight tamper-rejection gates; its inventory is pinned in [qualification evidence](../logs/m11-fastapi-qualification.json). The FastAPI image is selected explicitly for new matching benchmark projects and bound to trial and final verification. It does not change ordinary CLI defaults. A missing, changed, or unqualified image must block the affected work; generated projects cannot download dependencies or execute checks on the host. See [benchmark runtime selection](benchmarks.md#measurement-status-and-remaining-gates).

### Supervisor and recovery

Local repair and local review precede any exceptional supervisor request. Routine events and infrastructure failures do not authorize one. Opt-in, caps, redaction, budget reservation, and token accounting constrain permitted calls. An unresolved billing outcome stays `UNKNOWN` and is not resent automatically. The completed M9 gate includes mocked packet/budget/fence tests, hostile local-tool probes, and one authorized live subscription decision; its evidence is in [progress](../progress.md#2026-10-01--m9-live-gate-passed-and-milestone-complete). That live smoke is complete and should not be repeated for M11.

On resume, the conductor acquires its owner lock and validates worktree ownership, source hashes, candidate and publication records, and guest identity before scheduling new work. It preserves failed evidence and refuses ambiguous refs, Sandbox ownership, or supervisor billing. Pause and cancel receipts complete only after earlier work drains. See [operations](operations.md#resume-and-ambiguous-outcomes); a crash or timeout alone is not evidence of successful cancellation or project acceptance.

The shared cancellation token supports worker and integration threads through
per-loop futures and thread-safe notifications. First cancellation wins, and
drained waiters unregister. Focused and asyncio debug tests plus a [real threaded
replay](../logs/m11-threaded-probe-v15-20261018.log) qualify this routing. Injected
live cancellation and recovery measurements remain required for each counted
release comparison.

Cumulative repair inputs now bind immutable source and ownership records to
settled attempts, prior sessions/versions and the new claim's source manifest.
Inherited edits are checked against the original Git base and current write
scope; a rejected candidate also requires its exact ref/tree/parent and durable
rejected intent. Recovery revalidates lineage, and publication rechecks the
complete cumulative scope. Partial worker work is frozen only after its accepted
failure completion; stale completions cannot publish a checkpoint. Mutable
worker directories never become repair authority.

Completion check IDs are restricted to the approved session policy and bounded
by its check count. WorkerSession independently rejects unapproved IDs when a
provider ignores the grammar. Repairs must inspect inherited changed, existing,
scoped Python files through verified 1024-byte reads; absent and protected files
cannot be added to this inspection set by model text.

## Collected evidence and open gates

| Gate | Current evidence | Release status |
| --- | --- | --- |
| Windows Sandbox isolation | [M6 live qualification](m6-sandbox-testing.md#live-qualification-checklist) records fixed checks, host-path and network denial, resource limits, and eight tamper classes. | Passed for the original qualified image. |
| FastAPI guest image | [M11 qualification record](../logs/m11-fastapi-qualification.json) and [progress](../progress.md#2026-10-10--m11-guest-qualification-complete-and-explicit-image-selection) record ten live gates, inventory rechecks, and explicit hash-bound selection. | Passed for the separately qualified image. |
| MCP and package interface | [Benchmark documentation](benchmarks.md#mcp-stdio) specifies the nine tools and IPC boundary. The [v20 wheel inspection](../logs/m11-wheel-v20-20261023-inspection.log) passed for a `0.1.0.dev0` development wheel; all 97 packaged Python modules match the source bytes. | Implemented and tested; final release package is pending. |
| Current source regression | [v20 qualification](../logs/m11-v20-qualification-20261023.json) records 927 passed and one known Windows symlink-privilege skip, 51 focused passes, scoped Ruff and compilation. | Passed for the recorded v20 source pin; live release gates remain open. |
| Representative live acceptance | [v19 live evidence](../logs/m11-v19-live-final-evidence-20261023.json) records acceptance false: zero integrated, four blocked and one pending. All five guests stopped. [Application Control diagnosis](m11-guest-trust-blocker.md) establishes a runner launch refusal. | Open. This infrastructure failure cannot measure repair quality or qualify v20. |
| Recovery and release comparison | The benchmark gate requires successful per-trial cancellation/recovery, measured field coverage, source-consistent repetitions, and a supported slot recommendation. A retained longer-root setup failure has a `RUNNING` project despite drained processes ([progress](../progress.md#2026-10-11--m11-deterministic-prerequisite-inspection)). | Open; investigate the retained failure and complete the matrix before release. |

The one-slot M8 profile remains the qualified default. Two decoding slots require the [measured promotion criteria](localforge-approved-plan.md#23-hardware-benchmark-plan): no OOM, crashes, or context failures; at least 512 MiB free VRAM at peak; no meaningful quality regression; and at least 10% throughput improvement. The default [comparison matrix](benchmarks.md#comparison-matrix-and-resumption) covers three frozen projects, one/two logical workers, reviewer and supervisor variants, and three repetitions per configuration while retaining one decoding slot. Results from different implementation or settings hashes cannot be combined into a release claim.

## Operating limits

V21 separates operational qualification from quality-trial outcomes. The
[producer and evidence contract](m11-stall-audit.md) require actual native probes,
conductor regression coverage, matching implementation/settings pins and intact
raw artifacts. Individual quality-trial lifecycle fields remain unmeasured.
The native preflight runs through the ordinary pinned verifier before benchmark
task creation or model loading. It does not grant new command or filesystem access.

Use only qualified, hash-pinned runtime/model assets and the trusted Python checks. Preserve retained failure records and private audit artifacts; they may contain untrusted source or output and should not be copied into MCP responses or public benchmark reports. Keep state and assets outside generated repositories. Treat a timed-out transmitted client request as unknown until its operation receipt is inspected. There is no broad recursive cleanup or blind billing reset. The exact release decision belongs to the [benchmark gate](benchmarks.md#measurement-status-and-remaining-gates) and a final report with measured limits and asset hashes, which has not yet been produced.

Worker check access is the union of task-required IDs and the trusted profile's
syntax/lint descriptors. It cannot expose another task's tests or alter the
conductor's required verification. Historical check feedback is bounded to one
record through a validated same-task/same-base chain of at most eight ancestors;
its labelled evidence remains inside the immediate previous attempt item. No
historical or diagnostic text changes tools, scope, policy or execution authority.

Threaded integration holds the shared Sandbox slot acquired on the owning loop;
the trial thread never awaits an asyncio semaphore. Model-free tests prove
exclusion and release for both passing and rejected integration checks. Native
two-worker qualification remains open. Executable trust diagnosis changed no
host/guest policy, asset signature, runtime pin or isolation setting. The user
reports no available signing certificate; a supported trust route is required
before another native benchmark.
## Linux execution migration, 2026-10-26

The approved replacement execution boundary now has a live-qualified Ubuntu
Hyper-V VM and rootless Docker backend. See [setup and scoped evidence](setup-linux-executor.md).
The current source-bound attestation is `build/linux-vm/qualification.json`.
This supersedes Windows-only execution for newly configured Linux projects;
historical Windows evidence and pins remain intact. Linux representative
benchmark qualification and release acceptance remain pending.

The one authorized V36 subscription pilot on 2026-11-01 stopped on an UNKNOWN
outcome after one call. Its reservation and no-resend fence remain active;
cleanup passed and no guided repair was authorized. V37 records content-free,
durable transport diagnostics without logging prompts, captured output or
arbitrary exception text. Fixed diagnostic hints never establish an unbilled
outcome or grant permission to retry. See the [pilot result](../logs/m11-v36-pilot-result-20261101.json)
and [failure-evidence change](m11-v37-transport-diagnostics.md).

