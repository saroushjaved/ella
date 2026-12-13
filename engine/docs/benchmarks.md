# LocalForge benchmark and release gate

M11 is in progress. The MCP interface is implemented and tested. Representative
live project repetitions and complete measurement coverage are required before
claiming V0.1 release readiness. The one-slot M8 recommendation remains in effect.

Current evidence (2026-11-01): the approved9B/8K local model produced a real
[accepted expense CLI project](../logs/m11-v39-expense-success-20261101.json):
5/5 canonical tasks integrated locally, all5 first attempts passed,55 local
calls, zero cloud calls,17m20s. All39 verification runs stopped and the final
executor audit/model inventory passed. The earlier900-second timeout remains
separate. Larger-project launch was deliberately held before project/model work
while a public-report timing truncation defect was repaired.

[M40](m11-v40-complete-verification-timing.md) preserves complete verification
timing from durable SQL/runtime events. Its exact source passed1,210 regressions
with one known Windows symlink skip,67 focused tests, all111 packaged-module
comparisons, fresh Linux isolation/lifecycle probes and94 operational tests.
Representative larger projects, reproducibility and the complete comparison
matrix remain open. The candidate model remains unpromoted pending those gates.
See the [current checkpoint](../logs/m11-checkpoint-2026-10-26.json).

The prior [single supervised pilot](../logs/m11-v36-pilot-result-20261101.json)
remains UNKNOWN with its reservation and no-resend fence intact. That one-pilot
authorization is used; current local work authorizes no further cloud calls.
Historical results below retain their original source/settings pins.

Earlier workflow: see the [2026-10-24 stall audit](m11-stall-audit.md). V21 adds a
fixed native preflight before model/project work and a separate source/settings-
bound operational qualification. Historical results below retain their original
pins. The unchanged runner passed a fresh fixed probe on 2026-10-24; a certificate
is no longer an observed prerequisite on that guest.

On 2026-10-25, retained v21 qualification was collected and independently checked:
945 regression tests passed with one known Windows symlink skip, both-image native
cancellation/recovery evidence passed validation, and all 99 packaged Python modules
matched the unchanged source. The original process handles expired; complete JUnit
and logs establish completion, while original process exit codes are unavailable.
See the [v21 qualification](../logs/m11-v21-qualification-20261025.json) and
[current checkpoint](../logs/m11-checkpoint-2026-10-25.json). The one-worker,
reviewer-enabled, cloud-disabled expense trial at `build/m21live1` completed:
one task integrated, three blocked, CLI pending, acceptance false. All14 guests
stopped and the model exited. The [diagnosis](m11-v21-expense-diagnosis.md) records
code/repair failures and an integration-failure counter defect corrected in v22.
The original v21 result stays immutable. [V22 qualification](../logs/m11-v22-qualification-20261025.json)
passes 950 tests with one known skip, scoped lint/compilation, offline wheel/isolated
inspection, and both-image native operational evidence plus 61 control/recovery
tests. No v22 quality trial has started; representative acceptance remains open.

V23 tracks required imported module presence throughout a worker attempt,
including inherited repair source. Deleting a required module reactivates the
existing creation gate before checks or completion. The [investigation](m11-v23-import-presence.md)
records the retained failure and regression evidence. [V23 qualification](../logs/m11-v23-qualification-20261025.json)
passes 961 tests with one known skip, 122 focused and 19 import-presence tests,
offline wheel/inspection, both-image native lifecycle probes and 61 control/recovery
regressions. Earlier source-bound qualification remains historical; no fresh
representative quality result has been collected at this pin.

An eight-call [read-only replay](m11-v23-repair-replay.md) found no structural
improvement from added generic repair guidance on four retained failure frames.
The candidate prompt was not promoted. No generated action was executed and the
model stopped afterward; this diagnostic is separate from representative acceptance.

V24 binds completion check IDs to actual broker requests. Its controlled replay
fixes the retained duplicate-ID completion with the same prompt and input frame.
Full regression passes 971 tests with one known skip, focused worker tests pass
101 cases, and offline packaging/inspection pass. [Native qualification is blocked](m11-v24-completion-checks.md)
by guest Application Control refusing the unchanged unsigned runner. All failed
roots remain intact; no live quality repetition started at this source pin.

The final 2026-10-18 v18 source passed 910 tests with one known Windows symlink
skip, focused repair/recovery tests, lint/compilation and isolated wheel inspection.
Cancellation now works across worker and integration event loops, and wholly
unchanged patches fail before filesystem mutation. The fixtures contain a
protected Ruff import-classification setting so creating source modules cannot
invalidate protected test formatting. All 33 contract ASTs are unchanged; the
affected contract IDs and manifest hashes were explicitly refrozen. Earlier
roots cannot be combined with these pins. See the [current checkpoint](../logs/m11-checkpoint-2026-10-18.json).
Exhausted retry histories now settle as blocked tasks, and quiescent blocked
jobs finish with a paused project and durable receipt. The v15 live run exposed
the prior preparation loop; its interruption is retained as a blocked diagnostic.

V17 repairs retain immutable cumulative snapshots in fresh worktrees at the
original task base. Source/ownership records, scope, prior session/version,
candidate refs, rejected integration intents and claim freshness are validated.
Partial worker failures preserve safe checkpoints; failures before editing and
interruptions retain their immutable inputs. Mutable worker leftovers are not
reused. The final candidate still has the original task base as its sole parent,
including when the integration tip advances independently.

The fresh v17 trial stopped at model readiness before any attempt or guest:
post-load free VRAM measured 399 MiB against the qualified 512 MiB minimum.
Its root is preserved as a blocked startup diagnostic and counts as no completed
repetition. No slot, memory, model or benchmark-fixture policy was relaxed.

After the user freed GPU memory, readiness passed at 1949 MiB. A fresh v17b
trial completed in 693.98 seconds with **acceptance false**: the export task
integrated, three tasks blocked and one remained pending. Four immutable repair
inputs match their retained checkpoints; all six guests stopped, and the
project settled PAUSED without an exhausted-retry loop. The run records one
completed result, not a successful project. Cancellation/recovery injections
remain unmeasured. See the [live evidence](../logs/m11-v17b-live-final-evidence-20261018.json).

V18 binds completion check IDs and array length to the session's approved
checks, with independent worker validation. Repairs must inspect inherited
changed Python source through the existing scoped, 1024-byte verified read
gate. The offline wheel passes isolated inspection and all 96 packaged Python
files match source. The fresh cloud-disabled one-worker repetition completed
with acceptance false: one task integrated, three blocked and one pending.
Storage and export returned valid bounded completions; storage later failed
integration lint, while export integrated. All twelve guests stopped, with zero
active attempts. Six repair inputs match their immutable checkpoints.
See the [v18 live evidence](../logs/m11-v18-live-final-evidence-20261018.json).
Results remain separate from earlier source pins. The next repair must address
trusted lint-check availability and retain outstanding check diagnostics across
later non-progress failures; acceptance checks and fixtures remain unchanged.

## MCP stdio

Start the conductor as described in [operations.md](operations.md). Launch the
trusted MCP child with the installed LocalForge Python environment:

```powershell
uv run --offline python -I -m localforge.mcp.server --state-root 'D:\LocalForge-State'
```

`python -m localforge mcp --state-root ...` is also available. The MCP process
connects only to an existing current-user authenticated pipe. It does not launch
the conductor, write SQLite, call Git, execute generated code, expose filesystem
resources or offer a host shell. The nine tools are the approved create, plan,
start, status, get-task, get-failures, pause, resume and cancel operations.

The transport implements bounded UTF-8 JSON-RPC messages separated by newlines,
with protocol output on stdout and diagnostics on stderr. It negotiates
`2025-11-25`, then requires `notifications/initialized` before tools can run.
These rules follow the [MCP transport](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)
and [lifecycle](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle)
specifications. The server advertises only tools, with no sampling, prompts,
resources or protocol task capability.

Tool results contain safe receipt metadata in text and the bounded response in
`structuredContent`, following the [tools specification](https://modelcontextprotocol.io/specification/2025-11-25/server/tools).
Accepted work is queued; observe project status and its safe operation summaries.
Completed cancellation receipts mean previous work has drained. Transport
cancellation notifications do not implicitly cancel a project operation.

Mutating tools accept optional `operation_id` and `expected_version`. Reusing an
operation ID requires its original version. Exact request retries are idempotent;
a timeout after transmission preserves UNKNOWN and never replays automatically.
MCP request IDs also deduplicate within a bounded session. Reusing an evicted
request ID fails safely. A fresh MCP session still relies on conductor operation
IDs for durable retries.

Create admits an existing clean repository. It cannot initialize arbitrary
nonempty directories. Supervision defaults off. Project budget overrides can
only lower configured caps and cannot change providers, global budgets or policy.
Task reads verify project ownership and exclude free-form prompt/contract text.
Failure retrieval is limited to 1–100 entries and exposes safe artifact references.

## Frozen projects

Packaged manifests are under `src/localforge/benchmarks/projects`. SHA-256 pins
are in `benchmarks/catalog.py`; the loader rejects edits. Each task's canonical
UUID4 is derived deterministically from its benchmark ID, key and protected
contract hash. Separate repetitions use separate project databases, retaining
the same canonical identities for comparisons.

| Project | Tasks | Scope | Offline imports beyond standard library/pytest |
| --- | ---: | --- | --- |
| expense_cli | 5 | Decimal cents, SQLite ledger, totals, CSV, CLI integration | None |
| url_shortener | 10 | FastAPI, SQLite, auth, codes, URL safety, rate limits, REST/security tests | fastapi, httpx, pydantic |
| job_service | 18 | Persistent jobs, idempotency, handlers, retries, auth, rate limits, metrics, integration/security | None |

The one-time freeze builder is `scripts/freeze_m11_benchmarks.py`. It refuses to
overwrite existing manifests. Do not rerun it to resume measurements.

Seeded `validation/test_<key>.py`, pytest configuration and the baseline test are
outside every model write scope. The trusted Python check profile adds a fixed
`task.<key>` pytest command for each contract. Candidate integration rechecks
normal checks, the candidate's contract and all previously integrated contracts;
future contracts run only when their tasks exist. Final verification runs every
protected contract against the exact integration tree in Windows Sandbox.

## Comparison matrix and resumption

The default full matrix has 72 repetitions: three projects × one/two logical
workers × reviewer disabled/enabled × supervisor disabled/enabled × three repeats.
All use one qualified decoding slot and one Sandbox slot. Two-slot repetitions
remain excluded until the promotion gate is met. Enabling two slots in a manifest
alone cannot promote them; the live executor refuses that unqualified mode.

The harness is itself a trusted conductor owner. It uses the existing control,
repository, runtime and Sandbox components, acquires exclusive ownership and
persists operation/fixture identity before running work. It never executes a
generated implementation or acceptance test on the host.

Start one bounded local repetition from this checkout:

```powershell
.venv\Scripts\python.exe -m localforge.benchmarks.harness --root build\m11-live --assets-root . --project expense_cli --workers 1 --reviewer enabled --supervisor disabled --max-trials 1
```

Repeat the same command to perform the next unfinished repetition. Completed
results remain immutable and are skipped. The default supervisor selector is
disabled. Exceptional recovery measurements require both `--supervisor enabled`
and `--allow-supervisor-measurements`; ordinary repair failures still cannot
authorize Astra calls. No M9 live smoke is repeated. Trusted settings from
`--config` retain the same caps across comparison configurations.

Read existing coverage without executing work:

```powershell
.venv\Scripts\python.exe -m localforge.benchmarks.harness --root build\m11-live --assets-root . --summary-only
```

Each repetition has `record.json`, `repo`, `state` and retained verification/model
artifacts. Checkpoint stages are new, seeded, initialized, planned, running and
reported. Resume verifies fixture/configuration/execution identity and canonical
task IDs. Interrupted work uses normal M10 recovery. A partially seeded fixture
without its durable checkpoint refuses with `fixture_preparation_incomplete`;
preserve it for inspection instead of overwriting or deleting it.

Exit 0 requires the complete release matrix and required measurements to pass.
Exit 1 currently includes partial coverage, a prerequisite block or unsuccessful
acceptance. Per-repetition records and `summary.json` identify which condition
applies. A blocked prerequisite can be retried after qualification; a completed
unsuccessful measurement is retained as a result and is not silently rerun.

## Measurement status and remaining gates

The exporter records measured task/autonomy counts, attempts, wall time, local
and supervisor usage, command durations, compactions, failures and immutable
report references. Missing fields remain null. Simulated execution is explicitly
labeled and cannot pass a live release gate.

Queue time measures the wait for the decoding semaphore. Sandbox cold start is
the wall time of a successful `wsb start` command. Output rates require complete
response/audit counts bound to each attempt and role; interrupted or older event
schemas stay unavailable. Token throughput is output tokens divided by provider
call latency, including prompt processing, rather than a decode-only speed.

Host resources are sampled at a nominal two-second interval, with initial/final
samples and durable completion markers. Peaks describe whole-host physical RAM
in use, whole-host CPU utilization and one GPU's memory use; background apps are
included, and unsampled instantaneous peaks may be higher. CPU uses deltas from
[GetSystemTimes](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-getsystemtimes),
RAM uses [GlobalMemoryStatusEx](https://learn.microsoft.com/en-us/windows/win32/api/sysinfoapi/ns-sysinfoapi-memorystatusex),
and the fixed [NVIDIA query](https://docs.nvidia.com/deploy/nvidia-smi/index.html)
records used/free memory and GPU identity. Missing/failed queries, interrupted
sampling, a device change or the sample limit keep the corresponding peaks null.
No dependency, shell command input or generated host execution is introduced.

Private model diagnostics retain the last four exchanges per worker/reviewer
attempt in conductor-owned `model-audits`. Events and benchmark exports contain
only safe counters/error classes. These transcripts must not be copied into MCP
responses or public benchmark results. Three identical failed tool calls against
unchanged source stop the attempt locally without consuming its remaining turns.
Three identical successful observations (including dispatched checks that return
a failing test status) against unchanged source also stop locally. A mutation
starts a fresh observation budget. Protected run_check returns at most 512 UTF-8
bytes from each verified output artifact's tail, marked as truncated when needed.
Full artifacts stay private and intact; excerpts are untrusted repair evidence.
If a latest accepted patch action would overflow the fixed local input budget,
the tokenizer adapter replaces its code body with a hash-bound receipt. It keeps
the exact current tool result, source hash, context and policy; the original action
stays in private audit and files remain readable through the broker. Failed/stale
patches and still-oversized context/results fail closed. No model call chooses
what to compact, and context/output limits remain unchanged.

Every new live trial pins Python implementation bytes, base settings and its
execution deadline. `--timeout-seconds 300` gives a diagnostic a shorter deadline;
the conductor then drains safely and persists PAUSED. The default comparison
deadline is 7200s. Resume
refuses changed pins before work; release comparisons require one implementation
and settings hash across the full matrix. Legacy results are retained and cannot
be mixed into that gate. Do not edit source during a live comparison; the exporter
also checks its implementation pin before producing the result.

V21 reports `comparison_complete` independently of acceptance outcomes and the
release decision. Full comparable measurements are required across the matrix.
Release additionally requires a configuration with three successful repetitions
for each project and validated operational qualification supplied through
`--operations-evidence`. The `scripts/qualify_m11_operations.py` producer exercises
native cancellation/recovered guest teardown for both images plus conductor
cancellation and SQLite/Git restart regressions. Raw evidence, source and settings
bindings are checked; quality trials retain null lifecycle fields because they
were not individually fault-injected. No missing measurement is invented.
One scoped diagnostic was deliberately crashed after generated-code failures;
the existing recovery path fenced its attempt, restarted its task and passed an
idempotent repeat without inference. That evidence is retained separately and
does not populate cancellation/recovery fields across the comparison matrix or
substitute for current operational qualification.

The qualified base M6 image lacks FastAPI/httpx/Pydantic. A separate candidate
image is prepared at `build/m11-runtime-fastapi`, using `docs/benchmarks-fastapi.in`
and its hashed lock. Primary [FastAPI](https://pypi.org/project/fastapi/0.143.0/),
[HTTPX](https://pypi.org/project/httpx/0.28.1/) and
[Pydantic](https://pypi.org/project/pydantic/2.14.0/) package metadata informed
these guest pins. Production LocalForge dependencies stay unchanged.

`scripts/prepare_m11_fastapi_runtime.py` refuses to overwrite an image, checks
the M6 inventory before/after copying and installs only hash-checked binary
wheels into the new guest directory. Do not rerun preparation after it succeeds.
`scripts/qualify_m11_fastapi_runtime.py` adds a fixed in-process API/TestClient
fixture to the existing sealed Sandbox smoke/security workflow; its fixture
never executes on the host. Qualification and explicit trusted runtime selection
must pass before URL-shortener repetitions. No generated project may download
dependencies or fall back to host execution. Existing M6/M8 qualification remains
valid for its original image/model; the prepared candidate is not auto-admitted.
The candidate's API/isolation, resource-limit and eight live tamper-rejection
probes passed; both original/new inventories were rechecked. Qualification
evidence is `logs/m11-fastapi-qualification.json`. Its prepared manifest retains
the original pending marker as an immutable preparation record; the explicit
qualified runtime pin in the conductor is authoritative for admission.

Pass `--enable-qualified-fastapi-runtime` to the benchmark harness to select it
for new FastAPI benchmark projects. The choice is pinned in comparison settings
and recorded as `sandbox_runtime_hash` in project policy before execution. Trial
and final verification must match that hash. Existing projects without this
field continue to use the original M6 image; the option cannot migrate them.
A project selecting the new image cannot resume with the option disabled.
This benchmark option does not change ordinary CLI conductor defaults.

Worker-v9 retains the compact tool guide introduced in v5 instead of duplicating
full machine schemas in the prompt. The exact generation/broker schemas and
qualified 4096/2816/1024 context/input/output limits are unchanged. The pinned
tokenizer replay helper `scripts/check_m11_worker_frame.py` verifies saved failing
frames without inference; it preserves the latest check result and context.

Before mutation, checks or completion, the conductor requires a successful
bounded prefix read of existing Python files explicitly named by the task's
approved pytest commands. Paths come from the pinned snapshot and trusted argv,
including pytest selectors and working directories. The inspection phase narrows
the existing response schema to read_file with max_bytes=1024; worker-side checks
reject providers that bypass that schema. Failed reads do not unlock other tools.
The broker verifies the full file hash before returning an excerpt, with a 1 MiB
file-read ceiling. Full test/source inspection can continue through normal tools
after the required prefix read. No benchmark implementation is supplied to the
model and no command or write authority is added.

The broker binds completion `changed_paths` to its verified current workspace
state. Created Python modules that import themselves are rejected before write;
the worker prompt also distinguishes the protected test contract from production
module content. These guards followed the v7–v9 local diagnostics.

Retries consume immutable local failure records tied to the originating attempt,
task, base revision, manifest and fingerprint. The worker receives a bounded
untrusted summary and evidence hash; full records/check artifact hashes remain
private. Reviewer repair findings are bounded and source-checked before rebuilding
worker context. Neither form of evidence can grant tool or command authority.
When full repair summaries do not fit the conservative context byte budget,
deterministic compact summaries retain the prior failure/check and first review
finding with a hash of the full feedback. Excerpts shrink to 80/40/16 bytes; the
immutable full records and source bindings stay unchanged. Feedback records are
published only after the coordinator accepts the failure, so stale messages have
no filesystem effects. A crash between settlement and optional record publication
leaves explicitly unavailable legacy evidence.
If required repair evidence still cannot fit, the conductor fails the attempt before
inference rather than silently dropping it. These repairs need fresh live
diagnostics; they do not by themselves satisfy representative benchmark acceptance.

A failed trial integration check now leaves the integration ref unchanged,
persists a rejected intent, and records bounded check evidence for a local
repair attempt. It does not stop the whole project merely because Ruff or a
protected check rejected one candidate. The three protected benchmark seeds
were refrozen with import ordering only because their baseline tests failed the
pinned Ruff check. Canonical task IDs and fixture manifest hashes changed; old
diagnostic roots cannot be compared with the new fixture pin. All three baseline
seed trees pass Ruff after the refreeze.

Read [progress.md](../progress.md) for exact commands, logs, current processes and
the next unfinished action. M11 is complete only after representative live
results, measurement coverage, security/recovery regression and packaging pass.

Workers may additionally select the existing trusted profile syntax/lint checks
(`compileall` and `ruff` in the baseline profile). Task-required acceptance checks
still run independently in the conductor. Global pytest, future task checks and
optional type/integration checks are not added by this allowance.

When the immediate failure has no check evidence, repair context can retain one
older check-bearing record among at most eight validated ancestors beyond the
immediate previous attempt.
Every link must match the task, original base and decreasing ordinal; each record
retains its checksum and attempt/source/fingerprint binding. The older check is
labelled historical inside the immediate item, including after compacting or
review guidance. It is not a current-source result. Missing optional older records
do not invent output. Bounded excerpts prefer a recognizable diagnostic and its
following context over verbose footers; full verified artifacts stay intact.

V20 acquires the existing shared Sandbox admission slot on the owner event loop
across threaded integration verification. Deterministic real-conductor tests
cover publication, rejection and release before a contending guest can enter.
Recovery precedes worker admission; final project verification follows drained
workers. The [v20 qualification](../logs/m11-v20-qualification-20261023.json)
records 927 passed, one known symlink skip, 51 focused passes and inspected wheel
bytes. Native two-worker qualification is still open. The latest v19 live trial
could load the model but could not start the guest runner; see the
[guest trust prerequisite](m11-guest-trust-blocker.md). No v20 live result or
successful project acceptance is claimed.
# Linux executor status — 2026-10-26

The approved Linux VM/container backend is [provisioned and live-qualified](setup-linux-executor.md).
V26 adds native Linux prerequisite and source/settings-bound operational-evidence
adapters. `LiveExecutor` retains `linux_benchmark_qualification_pending` for
missing, stale or modified evidence and runs a fresh protected dependency probe
before every trial. Raw Linux lifecycle records cannot be replaced by Windows
records. Container startup timing is measured separately from historical VM boot
timing. Infrastructure and fixed dependency probes do not count as representative
project or comparison trials. The current checkpoint records any separately run
local diagnostic. Historical records retain their original source identities;
cloud comparisons still require explicit authorization.

