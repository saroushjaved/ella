# LocalForge operations

M10 exposes the native Windows command line. The conductor owns SQLite, Git,
model processes and Sandbox instances. Clients use a bounded, authenticated
current-user named pipe. Generated code runs in the explicitly selected qualified
executor. The [Linux VM/container setup](setup-linux-executor.md) is live-qualified;
historical Windows-backed projects retain their original runtime pins.

## Prerequisites and locations

Use the qualified assets described in [models.md](models.md) and the existing
M6 runtime/guest-runner package. The current qualified bundle contains:

- `build/m8-model/qwen2.5-coder-7b-instruct-q4_k_m.gguf`
- `build/m8-llama-build/bin/llama-server.exe`
- `build/m8-cuda-toolkit/bin`
- `build/m6-runtime` and `build/m6-runtime-manifest.json`
- `build/guest-runner/LocalForge.GuestRunner.exe`

Runtime inventory, runner, model and server pins are checked before use. The
supported production profile is Qwen with one decoding slot, one Sandbox slot
and up to two logical workers. Worker/reviewer endpoints must match the owned
loopback server at `http://127.0.0.1:8080/v1`. An unsupported setting fails
explicitly. Providers remain injectable for deterministic tests.

Keep the state root outside every generated repository, preferably at a short
absolute Windows path. Keep assets outside generated repositories too. Do not
put state inside `.git` or a generated project. Admission requires a clean Git
repository and rejects hooks, unsafe metadata and unexpected ref changes.

From `ella_v1\engine` in PowerShell (after `uv sync --locked --dev`):

```powershell
$lfPython = (Resolve-Path '.\.venv\Scripts\python.exe').Path
$lfAssets = 'D:\LocalForge-Assets' # explicitly configured external runtime assets
$lfState = 'D:\LocalForge-State'
& $lfPython -m localforge doctor
```

`doctor` is read-only. `config validate <file.toml>` validates configuration.
The default production context is 4,096 tokens: up to 2,816 input, 1,024 output
and a 256-token safety margin. The pinned local tokenizer counts the rendered
prompt without inference. Only complete older tool exchanges may be omitted;
policy, source context and the latest result remain. Oversized mandatory input
refuses before completion rather than silently exceeding the context limit.

## Initialize, plan and run

Admit an existing clean repository:

```powershell
& $lfPython -m localforge init 'D:\Projects\HelloCLI' --objective 'Create and test a tiny Python CLI' --state-root $lfState --assets-root $lfAssets --json
```

Use `--create-repo` only for an explicitly new, empty directory. Choose
`--profile python_cli` or `--profile fastapi`; arbitrary-language execution is
outside this milestone. The response includes the project UUID, operation UUID
and project version. Save those values. For `init` and `build`, the project UUID
is the request operation UUID, including when the initial response is lost.

```powershell
$lfProject = '<project UUID from init>'
& $lfPython -m localforge plan $lfProject --state-root $lfState --assets-root $lfAssets --json
& $lfPython -m localforge status $lfProject --state-root $lfState --json
& $lfPython -m localforge run $lfProject --state-root $lfState --assets-root $lfAssets --json
```

`plan` asks the local planner for a bounded DAG. A reviewed structured plan can
instead be submitted with `--plan-file <path.json>`; it does not call a planner.
The initial canonical task IDs are frozen and the DAG is persisted atomically.
This interface does not replace an already frozen plan. A minimal plan file is:

```json
{
  "schema_version": 1,
  "action": "plan",
  "summary": "Create and test a CLI",
  "tasks": [{
    "schema_version": 1,
    "key": "cli",
    "title": "CLI and tests",
    "description": "Create src/hello.py and tests/test_hello.py, then run pytest",
    "dependency_keys": [],
    "write_scope": ["src", "tests"],
    "required_check_ids": ["compileall", "pytest", "ruff"],
    "priority": 1
  }]
}
```

`build <repository> --objective <text>` combines initialization, planning and
execution. It accepts the same `--plan-file` option. Long operations return
`accepted` promptly; this means queued work, not success. Use `inspect` with its
operation UUID to see its durable outcome. A single owner admits one project
job at a time; independent task scopes within that job may use two logical
workers sharing the qualified single inference/Sandbox/integration slots.

## Observe, pause and cancel

```powershell
& $lfPython -m localforge status $lfProject --state-root $lfState
& $lfPython -m localforge inspect $lfProject --operation '<operation UUID>' --state-root $lfState --json
& $lfPython -m localforge failures $lfProject --state-root $lfState --json
& $lfPython -m localforge pause $lfProject --state-root $lfState --json
& $lfPython -m localforge cancel $lfProject --state-root $lfState --json
& $lfPython -m localforge report $lfProject --state-root $lfState --json
```

Status includes task/attempt counts, dependency blockers, current recorded
actions, verification, integration refs, usage/budget, escalation and recovery.
Details are bounded with omitted counts; raw prompts, tool arguments and logs
are excluded. Usage is reported only from measured evidence. Legacy projects
without canonical/human-rescue metadata have unavailable autonomy rates.

Pause/cancel of active work returns `accepted` until the old job drains.
An atomic publication already underway may settle during draining; the cancel
receipt becomes `completed` only after that job can no longer mutate state or
refs. A paused project can resume. A cancelled project is terminal and its
artifacts/private refs are retained. Cancelling an active planning operation
fences its late proposal and leaves the project `draft`, so it can be planned
again without changing the established project state machine.

Reports are immutable, content-addressed JSON artifacts under the global state
root; their human summary describes that same snapshot. Check stdout/stderr
references resolve under `projects/<project hex>/artifacts/<prefix>/<hash>`.
Report output includes an artifact reference and summary; use the returned
relative path under the state root to read the complete JSON document.

## Resume and ambiguous outcomes

```powershell
& $lfPython -m localforge resume $lfProject --state-root $lfState --assets-root $lfAssets --json
```

Resume queues recovery before scheduling or model loading. The owner lock
establishes sole conductor authority. Recovery validates source/worktree
ownership and hashes, interrupts stale attempts, allocates new attempt IDs,
and reconciles durable candidate/publication evidence. It stops only guest
instances with matching durable ownership and request identity. It preserves
failed artifacts, orphan preparation records and private refs.

Recovery refuses unexpected repository refs, missing/changed descriptors,
unproven Sandbox ownership and unresolved supervisor outcomes. It never
infers successful verification from a branch and never replays supervisor
requests. A dead-session RESERVED call becomes UNKNOWN, retaining its budget
reservation. UNKNOWN requires an explicit evidence-based operator resolution;
this CLI deliberately provides no blind billing-reset or force-publish switch.
Inspect the failed operation and `failures` output before deciding the repair.

Operation IDs identify exact requests. Reuse an ID only with identical command,
project, arguments and the original `--expected-version`. Completed receipts
replay their outcome; changed requests fail `operation_conflict`. Pending or
accepted receipts belonging to a dead conductor are marked
`operation_interrupted`; resume uses a new operation ID. The client normally
fetches the current project version automatically. Supplying an explicit
version makes stale mutations fail rather than silently taking newer state.

An IPC timeout after transmission exits 2 and prints the operation ID/version:
the outcome is unknown. Inspect it or retry that exact request. An absent pipe
may start a hidden conductor; an ambiguous transmitted request is never
automatically replayed. Exit 0 means the request completed or was accepted;
exit 1 means a typed operation failure. Parser/prerequisite errors exit 2.

## Exceptional subscription supervision

Projects opt in with `init`/`build --enable-supervisor`. Automatic settings must
also permit it. Routine events, unreviewed repairs, repeated identical failures
and infrastructure failures do not call Astra. Only an exhausted local repair
and review ladder with materially distinct failures can produce an exceptional
bounded packet. Caps use the stricter project/settings values.

The default adapter uses the saved ChatGPT/Codex subscription login and exact
qualified Codex executable/catalog hashes. Set `supervisor.codex_command` in
the trusted TOML configuration to a qualified executable path. An update that
changes its hash fails closed until qualification. Development tests inject
mocks and make no live calls. The optional Responses adapter remains separate;
the M10 operational factory does not implicitly select API billing.

Exceptional decisions are durable, source-bound review artifacts. Tasks remain
blocked for operator review of architectural/scope/acceptance changes. A cloud
decision cannot mark verification successful, publish a commit, run a tool or
silently replan the frozen architecture. Inspect its hashes/references and
review the decision artifact before authorizing subsequent changes.

## Conductor lifetime and retained state

The CLI starts an installed-package conductor with isolated Python (`-I`) and
a hidden window. Its diagnostics are under `conductor-logs`. It exits after
five idle minutes and stops only its owned model process. Use `--no-start` to
connect only to an existing owner. For visible foreground operation:

```powershell
& $lfPython -m localforge conductor --state-root $lfState --assets-root $lfAssets
```

Ctrl+C stops admission, drains work, pauses runnable projects and releases
the pipe/database/owner lock. After a crash, start the owner and explicitly
resume the project. Starting the owner does not automatically resume all
projects or spend model calls. Stale operation receipts are fenced at startup;
attempt/publication reconciliation occurs at the project resume gate.

Optional supervised repair uses `supervisor.max_guided_repairs_per_task = 1` in
the trusted configuration plus the project's existing supervisor opt-in and
automatic policy. The cap defaults to zero, including for existing projects.
A safe, settled `local_repair` decision can then authorize one additional repair
phase without changing scope, acceptance or trusted checks. A failed guided
repair blocks; resume after interruption reuses the saved decision and does not
send it again. Changed source, permissions or uncertain billing fence guidance.
Architectural and acceptance changes still require operator review. See the
[prepared pilot](m11-v36-pilot.md) for its exact authorization scope and separate
execution evidence. A single pilot does not authorize broader or repeated calls.

There is no recursive cleanup command. Keep state, source snapshots, candidate
records, verification artifacts, model logs and supervisor intents for audit.
If an orphan local server occupies the configured port after a hard process
kill, resolve it using process identity evidence; LocalForge does not kill an
unrelated process by a guessed PID. M11's MCP interface and benchmark work are
in progress; see [benchmarks.md](benchmarks.md) for launch commands, frozen
contracts and the remaining release gates.
