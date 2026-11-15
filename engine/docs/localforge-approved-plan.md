# LocalForge implementation plan

## 1. Executive architectural decision

Build LocalForge as a single-host Python 3.12+ control plane with one durable conductor process, one shared local inference server, two logical worker sessions, and deterministic verification.

The selected V0.1 defaults are:

| Area | Decision |
|---|---|
| Host | Native Windows 11; no WSL requirement |
| Project profile | Python CLI and FastAPI/server-rendered Python projects |
| Persistence | SQLite in WAL mode |
| Isolation | Windows Sandbox for generated-code execution and tests |
| Local model | Native CUDA llama.cpp server |
| Baseline model | Qwen2.5-Coder-7B-Instruct Q4_K_M |
| Logical workers | 2 |
| Inference decoding | 1 concurrent request initially; 2 only after benchmark qualification |
| Workspaces | One conductor-owned Git worktree per task attempt |
| Worker access | Typed broker tools; no unrestricted host shell |
| Astra | GPT-6 Astra through the OpenAI Responses API, automatic only within explicit project/global caps |
| Public control | CLI first and MCP stdio; FastAPI control API deferred |
| Cloud calls | Compact, redacted, structured packets; no full repository or raw conversation history |

The conductor owns every state transition, Git publication, budget reservation, and external side effect. Local models propose edits and diagnoses; deterministic software decides whether work is valid.

GPT-6 Astra is used through the Responses API with structured outputs and a dedicated supervisor adapter. The official model documentation identifies `gpt-6-astra` as the model ID and documents Responses API, function calling, structured outputs, prompt caching, and its current pricing and limits. [GPT-6 Astra model documentation](https://developers.openai.com/api/docs/models/gpt-6-astra), [latest-model guidance](https://developers.openai.com/api/docs/guides/latest-model)

## 2. Repository/environment findings

The workspace at `D:\003-Work\007-Agentic_Handler` is greenfield:

- No Git repository exists.
- No source files, manifests, README, or project-specific `AGENTS.md` files exist.
- `C:\Users\PC\.codex\AGENTS.md` exists but is empty.
- Git 2.55 and `rg` are available.
- Python resolves only to the Microsoft Store execution alias; a real Python installation is absent.
- WSL is not installed.
- Docker, Podman, llama.cpp, llama-server, and Ollama are not on `PATH`.
- Windows 11 Pro build `10.0.26200` is installed.
- CPU: AMD Ryzen 9 7900X, 12 cores.
- RAM: approximately 67.8 billion bytes, or about 63.1 GiB.
- GPU: NVIDIA GeForce RTX 5060, 8,151 MiB VRAM, driver 581.42.
- Approximately 1,445 MiB of VRAM was in use during inspection, leaving about 6.55 GiB at that moment.

The implementation must therefore include a prerequisite checker and must not assume that Python, Windows Sandbox, the CUDA toolkit, or the local model runtime are already installed.

User decisions incorporated into this plan:

- Native Windows only.
- Windows Sandbox is an accepted prerequisite.
- Python projects are the V0.1 target.
- Astra calls may run automatically within hard caps.

## 3. Assumptions challenged and corrections

| Proposed assumption | Correction |
|---|---|
| Two workers imply two simultaneous generations | Two workers share one model process. Default decoding concurrency is one; CPU context work, tool calls, and sandbox waits can overlap. |
| Git worktrees are a security boundary | Worktrees share Git metadata. Workers receive no `.git` directory and no common Git metadata. Git remains conductor-only. |
| Any passing worker response can complete a task | A task becomes a candidate only after required deterministic checks pass against an immutable source tree. |
| The whole repository should be sent to every model | Context is selected from task scope, imports, symbols, tests, instructions, diffs, and dependency files. |
| A first failure justifies Astra | Failures receive deterministic classification, one local repair, local review, and another repair before escalation. |
| Astra should decompose every project | A Python profile and local planner handle ordinary projects. Astra is called only for high-impact ambiguity, invalidated assumptions, or unresolved failures. |
| A merge conflict is a frontier-model problem | The conductor creates an integration trial and gives the conflict to a local repair worker first. |
| SQLite and Git can be committed atomically | They cannot. Durable integration intent plus conditional `git update-ref` publication is required. |
| Exactly-once execution is achievable | Reference publication is at-most-once and reconciled. External API calls can become `UNKNOWN` after a crash and are never silently duplicated. |
| WSL or containers are required for safe execution | V0.1 uses Windows Sandbox. If the feature is unavailable, LocalForge blocks execution rather than falling back to unsafe host execution. |
| Online dependency installation is harmless | Network is disabled by default. Python dependencies come from a pinned offline wheelhouse; network-required work is explicitly blocked or approved. |

## 4. Final architecture diagram

```mermaid
flowchart TB
    U[Human / Codex] --> CLI[CLI]
    U --> MCP[MCP stdio server]

    CLI --> IPC[Current-user named pipe]
    MCP --> IPC
    IPC --> C[Single LocalForge Conductor]

    C --> S[Scheduler and reducer]
    C --> P[SQLite state store]
    C --> E[Event sink and artifact store]
    C --> G[Repository manager]
    C --> V[Verification engine]
    C --> B[Budget governor]
    C --> X[Context engine]
    C --> A[Astra supervisor adapter]

    S --> W1[Logical worker A]
    S --> W2[Logical worker B]
    W1 --> Q[Shared inference queue]
    W2 --> Q
    Q --> L[llama.cpp server]
    L --> M[One loaded quantized model]

    W1 --> T[Typed tool broker]
    W2 --> T
    T --> G
    T --> X
    T --> SB[Windows Sandbox backend]

    G --> WT1[Attempt worktree A]
    G --> WT2[Attempt worktree B]
    G --> IR[Serialized integration trial]

    SB --> R[Fresh disposable Sandbox VM]
    R --> O[Immutable source snapshot]
    R --> Z[Protected result mailbox]

    A --> OA[OpenAI Responses API]
```

Trust boundaries:

- The conductor, state store, repository manager, and policy files are trusted.
- Worker model output and repository text are untrusted data.
- Generated project code and test commands execute inside Windows Sandbox.
- Astra receives only a bounded, redacted escalation packet.

## 5. Component responsibilities

Control plane:

- `Conductor`: owns the reducer loop, operation IDs, state transitions, cancellation, and recovery.
- `Scheduler`: derives ready tasks, claims attempts atomically, and applies capacity limits.
- `ProjectService`: creates projects, accepts plans, starts, pauses, resumes, and cancels.
- `PlanCompiler`: validates local or Astra-produced architecture and DAGs.

Execution plane:

- `WorkerSession`: runs a bounded model/tool loop for one attempt.
- `ToolBroker`: validates and executes typed file, search, diff, and verification requests.
- `RepositoryManager`: creates worktrees, exports snapshots, imports changes, creates candidate commits, and integrates.
- `SandboxBackend`: launches and tears down Windows Sandbox jobs.
- `Verifier`: runs trusted verification manifests against frozen snapshots.
- `ReviewService`: obtains structured local criticism after failed verification.

Inference plane:

- `InferenceProvider`: OpenAI-compatible local endpoint adapter.
- `WorkerModel`: shared llama.cpp process.
- `Supervisor`: isolated OpenAI Responses API adapter for Astra.
- `PromptRegistry`: versioned worker, reviewer, architecture, replan, and escalation schemas.

Persistence:

- SQLite stores state, transitions, attempts, tool calls, verification records, budget reservations, and event metadata.
- Content-addressed artifacts store large prompts, diffs, logs, reports, and snapshots.
- Git refs store immutable candidate and checkpoint trees.

External integrations:

- MCP stdio for Codex control.
- OpenAI Responses API for Astra.
- Windows Sandbox for untrusted generated-code execution.

## 6. Repository structure

```text
localforge/
  pyproject.toml
  uv.lock
  README.md
  LICENSE
  docs/
    architecture.md
    setup-windows.md
    security.md
    operations.md
    benchmarks.md
  scripts/
    hardware_benchmark.py
    verify_model_artifact.py
  src/
    localforge/
      __main__.py
      cli/
        commands.py
        output.py
      app.py
      config.py
      errors.py
      domain/
        project.py
        task.py
        attempt.py
        execution.py
        supervisor.py
        events.py
      conductor/
        service.py
        reducer.py
        operations.py
        recovery.py
        owner_lock.py
      persistence/
        sqlite.py
        migrations.py
        store.py
        artifacts.py
      scheduler/
        scheduler.py
        capacity.py
        readiness.py
      agents/
        worker.py
        reviewer.py
        planner.py
        prompts.py
      models/
        protocol.py
        openai_compatible.py
        llama.py
        fake.py
      context/
        provider.py
        selector.py
        python_symbols.py
        bundle.py
      tools/
        protocol.py
        registry.py
        executor.py
        patching.py
      repository/
        manager.py
        worktrees.py
        exchange.py
        integration.py
      sandbox/
        protocol.py
        windows.py
        guest_runner/
      verification/
        manifests.py
        engine.py
        results.py
      profiles/
        python.py
      supervisor/
        protocol.py
        openai_responses.py
        packets.py
        budget.py
        pricing.py
      mcp/
        server.py
        transport.py
      observability/
        events.py
        logging.py
        reports.py
      security/
        paths.py
        redaction.py
        policies.py
  tests/
    unit/
    scheduler/
    persistence/
    repository/
    sandbox/
    supervisor/
    recovery/
    e2e/
    hardware/
  benchmarks/
    projects/
      python_cli/
      fastapi_service/
      service_integration/
    harness.py
```

Important boundaries:

- `domain/` contains Pydantic models and transition rules without I/O.
- `conductor/` is the only module allowed to mutate orchestration state.
- `repository/` is the only module allowed to invoke Git.
- `sandbox/` is the only module allowed to execute generated project code.
- `supervisor/` is the only module allowed to import the OpenAI SDK.
- `mcp/` calls the conductor facade and contains no scheduling or Git logic.

## 7. Domain/data model

| Object | Required fields |
|---|---|
| `Project` | ID, objective, repository path, profile, initial SHA, integration ref/tip, plan version, architecture hash, policy snapshot, supervisor policy, status, optimistic version, timestamps |
| `Task` | ID, parent ID, task kind, description, priority, contract, acceptance criteria, relevant paths/symbols, write scope, validation policy, dependencies, next action, base SHA, candidate SHA, integrated SHA, active attempt, status, version |
| `TaskDependency` | task ID, prerequisite task ID, dependency type, project ID |
| `Attempt` | ID, task ID, ordinal, attempt kind, base SHA, input manifest hash, workspace path, session ID, status, failure class/fingerprint, checkpoint ref, candidate ref, timestamps |
| `AgentRun` | ID, attempt ID, role, prompt version, context artifact hash, model call ID, structured output artifact, status, token metrics |
| `ContextBundle` | ID, source SHA, selection policy version, instruction items, file items, diff items, test items, token budget, estimated tokens, truncation metadata, bundle hash |
| `VerificationResult` | run ID, source tree SHA, policy hash, environment image hash, command results, overall status, output artifact references |
| `ReviewResult` | verdict, severity-ranked findings, affected paths, confidence, recommended repair scope, reviewer model and prompt version |
| `EscalationPacket` | packet version, trigger, project/task IDs, architecture hash, task contract, dependency SHAs, candidate SHA, bounded context, diff, failures, attempts, reviewer diagnosis, question, redaction metadata, packet hash |
| `SupervisorDecision` | decision kind, diagnosis, allowed task/acceptance changes, proposed replan operations, confidence, safety flags, response ID |
| `ModelUsage` | provider, model, request ID, input tokens, cached tokens, cache-write tokens, output tokens, reasoning tokens when available, latency, estimated cost, billing state |
| `Event` | monotonic sequence, event UUID, entity IDs, event type, entity version, UTC timestamp, monotonic duration fields, structured payload, redaction status |
| `ArtifactRef` | SHA-256, kind, relative artifact path, byte length, retention class, redaction/truncation flags |

All identifiers are UUID4. Wall-clock timestamps are UTC; durations use monotonic clocks. Every model response and verification result references the source revision it was produced from.

## 8. Database schema

Use one SQLite database per LocalForge state root, shared by all projects on the host.

SQLite configuration:

- `PRAGMA foreign_keys=ON`
- `PRAGMA journal_mode=WAL`
- `PRAGMA synchronous=FULL`
- bounded busy timeout
- short write transactions
- no transaction held during inference, sandbox execution, or Git subprocesses

SQLite WAL provides reader concurrency but still has one writer at a time; the conductor remains the sole writer. [SQLite isolation](https://www.sqlite.org/isolation.html), [SQLite WAL](https://www.sqlite.org/wal.html), [SQLite foreign keys](https://www.sqlite.org/foreignkeys.html)

| Table | Key columns |
|---|---|
| `projects` | `id`, `objective`, `repo_root`, `profile`, `initial_sha`, `integration_ref`, `integration_tip`, `plan_json`, `plan_version`, `policy_json`, `status`, `version`, timestamps |
| `tasks` | `id`, `project_id`, `parent_id`, `contract_json`, `acceptance_json`, `write_scope_json`, `status`, `next_action`, `base_sha`, `candidate_sha`, `integrated_sha`, `active_attempt_id`, `version`, timestamps |
| `task_dependencies` | `project_id`, `task_id`, `prerequisite_id`, composite primary key |
| `attempts` | `id`, `task_id`, `ordinal`, `kind`, `previous_attempt_id`, `base_sha`, `input_manifest_hash`, `workspace_path`, `session_id`, `status`, `failure_class`, `failure_fingerprint`, refs, timestamps |
| `agent_runs` | `id`, `attempt_id`, `role`, `prompt_version`, `context_artifact_sha`, `model_call_id`, `result_artifact_sha`, `status`, timestamps |
| `tool_calls` | `id`, `agent_run_id`, sequence, typed request artifact, tool name, replay class, status, exit code, duration, output artifacts, truncation metadata |
| `verification_runs` | `id`, `attempt_id`, optional `integration_id`, `tree_sha`, `policy_hash`, `environment_hash`, status, command summary, output artifacts |
| `integrations` | `id`, `project_id`, `task_id`, candidate SHA, expected old SHA, trial SHA, published SHA, operation key, state, verification IDs |
| `model_calls` | `id`, project/task/attempt IDs, role, provider, model, request key, provider response ID, reserved limits, actual usage, price snapshot, billing state |
| `escalations` | `id`, project/task IDs, trigger, packet artifact SHA, state, response ID, decision artifact SHA, timestamps |
| `artifacts` | content hash, project ID, kind, relative path, byte length, retention status, redaction metadata |
| `events` | monotonic sequence, event UUID, entity IDs, event type, entity version, payload JSON, timestamp |

No separate worker table is required; logical workers are ephemeral slots. No separate checkpoint table is required initially: durable attempt rows, artifact hashes, private Git refs, and events form the checkpoint system.

Constraints and indexes:

- Foreign keys enabled on every connection.
- Unique `(task_id, ordinal)` for attempts.
- Partial uniqueness allowing only one live attempt per task.
- Indexes on task status/priority, dependency prerequisite, attempt status, event sequence, model billing state, and integration state.
- DAG validation rejects cycles and cross-project dependencies before plan acceptance.

## 9. State machines

Project lifecycle:

| State | Valid transitions |
|---|---|
| `DRAFT` | `READY` after plan validation and acceptance; remains `DRAFT` if planning fails |
| `READY` | `RUNNING`, `CANCELLED` |
| `RUNNING` | `VERIFYING`, `PAUSING`, `CANCELLED`, `FAILED` |
| `VERIFYING` | `SUCCEEDED`, `PAUSING`, `FAILED` |
| `PAUSING` | `PAUSED`, `FAILED` |
| `PAUSED` | `RUNNING`, `CANCELLED` |
| `SUCCEEDED`, `FAILED`, `CANCELLED` | terminal |

Planning is an operation recorded in events, not a permanent project state.

Task lifecycle:

| State | Valid transitions |
|---|---|
| `PENDING` | `ACTIVE` when atomically claimed; `BLOCKED` when a typed blocker is recorded |
| `ACTIVE` | `CANDIDATE` only after required checks pass; `PENDING` for authorized local retry; `BLOCKED`, `FAILED`, or `CANCELLED` |
| `CANDIDATE` | `INTEGRATING` |
| `INTEGRATING` | `INTEGRATED`, `PENDING`, `FAILED`, or `BLOCKED` |
| `BLOCKED` | `PENDING` only when the recorded blocker clears |
| `INTEGRATED`, `FAILED`, `CANCELLED` | terminal |

Readiness is derived. A task is ready only when all prerequisites are `INTEGRATED`, the project is running, no write-scope conflict exists, and no live attempt exists.

Attempt lifecycle:

```text
PREPARING → RUNNING → VERIFYING → PASSED
                         └──────→ FAILED
PREPARING/RUNNING/VERIFYING → INTERRUPTED
PREPARING/RUNNING/VERIFYING → CANCELLED
```

Terminal attempts never reopen. A retry receives a new attempt ID and session ID.

Escalation lifecycle:

```text
PROPOSED → RESERVED → IN_FLIGHT → RESOLVED
                    ├──────────→ FAILED
                    └──────────→ UNKNOWN
PROPOSED → DENIED
```

`UNKNOWN` preserves the reservation until provider evidence or explicit operator resolution exists.

Integration lifecycle:

```text
PREPARING → VERIFYING → READY → PUBLISHED
      └───────────────→ REJECTED
```

All transitions require expected entity version and session/attempt fencing. Invalid transitions are rejected and audited.

## 10. Core Python interfaces

```python
class InferenceProvider(Protocol):
    async def complete(
        self,
        request: ModelRequest,
        *,
        cancel: CancellationToken,
    ) -> ModelResponse: ...

    async def health(self) -> ProviderHealth: ...
```

```python
class Supervisor(Protocol):
    async def architect(self, request: ArchitectureRequest) -> ArchitectureDecision: ...
    async def replan(self, request: ReplanRequest) -> ReplanDecision: ...
    async def escalate(self, packet: EscalationPacket) -> SupervisorDecision: ...
    async def final_review(self, request: FinalReviewRequest) -> FinalReviewDecision: ...
```

```python
class Scheduler(Protocol):
    async def claim_ready(self, project_id: UUID, limit: int) -> list[Attempt]: ...
    async def handle_completion(self, completion: AttemptCompletion) -> None: ...
```

```python
class ContextProvider(Protocol):
    async def build(
        self,
        task: Task,
        attempt: Attempt,
        budget: ContextBudget,
    ) -> ContextBundle: ...
```

```python
class ToolExecutor(Protocol):
    async def execute(
        self,
        request: ToolRequest,
        session: ToolSession,
    ) -> ToolResult: ...
```

```python
class Verifier(Protocol):
    async def verify(
        self,
        snapshot: ImmutableSnapshot,
        manifest: VerificationManifest,
    ) -> VerificationResult: ...
```

```python
class RepositoryManager(Protocol):
    async def create_attempt_workspace(self, attempt: Attempt) -> Workspace: ...
    async def export_snapshot(self, workspace: Workspace) -> SnapshotManifest: ...
    async def import_changes(self, exchange: ExchangeManifest) -> ImportedTree: ...
    async def create_candidate(self, imported: ImportedTree) -> CandidateCommit: ...
    async def integrate(self, candidate: CandidateCommit) -> IntegrationResult: ...
```

```python
class Sandbox(Protocol):
    async def run(
        self,
        request: SandboxRequest,
        *,
        cancel: CancellationToken,
    ) -> SandboxResult: ...
```

```python
class StateStore(Protocol):
    async def transaction(self) -> AsyncContextManager[Transaction]: ...
    async def append_event(self, event: Event) -> None: ...
```

```python
class BudgetGovernor(Protocol):
    async def reserve(self, request: BudgetRequest) -> BudgetReservation: ...
    async def settle(self, reservation_id: UUID, usage: ModelUsage) -> None: ...
    async def mark_unknown(self, reservation_id: UUID, reason: str) -> None: ...
```

Typed worker tools:

```python
class ToolRequest(BaseModel):
    call_id: UUID
    name: Literal[
        "read_file",
        "search_code",
        "list_directory",
        "apply_patch",
        "git_diff",
        "git_status",
        "run_check",
    ]
    arguments: dict[str, Any]
```

`run_check` accepts a trusted command ID from the verification manifest. It never accepts an arbitrary shell string.

Every tool result includes:

```python
class ToolResult(BaseModel):
    call_id: UUID
    ok: bool
    value: Any | None
    error_class: str | None
    stdout: str | None
    stderr: str | None
    truncated: bool
    duration_ms: int
    artifact_refs: list[ArtifactRef]
```

## 11. Project execution data flow

1. `localforge build` validates the target path, Git condition, Python profile, supervisor policy, and sandbox prerequisite.
2. `RepositoryManager` initializes a clean Git baseline when explicitly requested for an empty directory.
3. `ProjectService` stores the objective, profile, policy snapshot, and initial SHA.
4. `PlanCompiler` performs deterministic repository inspection and local Python task planning.
5. If architecture confidence is low or the request is high-impact, `Supervisor.architect` produces a structured architecture decision. The conductor validates it and creates a plan revision.
6. The compiler validates task IDs, dependencies, write scopes, acceptance checks, and DAG acyclicity, then transitions the project to `READY`.
7. `Scheduler` atomically claims a derived-ready task, creates an attempt, captures the base SHA, and creates a conductor-owned worktree.
8. `ContextProvider` builds a bounded bundle whose source hashes match the attempt base.
9. `WorkerSession` sends the task contract and context to the shared local model.
10. The model emits one structured action at a time. The broker validates and executes reads, searches, patches, diffs, or trusted checks.
11. The worker emits a structured completion summary. The conductor records it but does not trust it as proof.
12. `RepositoryManager` freezes the tree and `Verifier` runs the protected manifest in a fresh Windows Sandbox.
13. On failure, the conductor classifies the result, retries simple local repairs, invokes the local reviewer when appropriate, and attempts a second repair.
14. If escalation criteria are met, `BudgetGovernor` reserves capacity, builds an `EscalationPacket`, and invokes Astra.
15. The conductor validates Astra’s decision and applies only permitted plan or task changes.
16. A passing attempt becomes a candidate. The repository manager creates a flattened candidate commit.
17. The serialized integration engine creates a trial from the current integration tip, verifies it, and publishes it with a compare-and-swap ref update.
18. Dependents become ready only after the prerequisite is `INTEGRATED`.
19. After all tasks integrate, the project enters final verification.
20. The conductor writes a report containing commits, tests, attempts, local autonomy metrics, escalations, costs, and unresolved risks.

## 12. Scheduler/concurrency design

- One conductor process owns an `asyncio` reducer queue.
- Worker coroutines never mutate SQLite or Git directly.
- Every completion contains `conductor_session_id`, `attempt_id`, and expected task version.
- Completions from old sessions, cancelled attempts, or superseded attempts are recorded as ignored.
- Separate semaphores control:
  - logical workers: 2
  - model decoding: 1 by default
  - Windows Sandbox jobs: 1
  - integration publication: 1
- Context gathering and non-executing tool calls can overlap.
- Tasks with overlapping declared write scopes are serialized. Packaging, lockfile, configuration, and migration changes use a conservative single lane.
- Scheduling order is descending explicit priority, then earliest ready time, then task ID.
- SQLite claims occur inside a short `BEGIN IMMEDIATE` transaction.
- Pausing stops new claims, drains bounded operations, and cancels remaining work after a grace period.
- Cancellation stops the complete sandbox process tree and invalidates the attempt session.
- Shutdown persists state before releasing the owner lock.
- A second conductor cannot start for the same state root because ownership uses an OS-level exclusive lock or named mutex; PID files are diagnostic only.

## 13. Local inference architecture

Initial runtime:

- Native Windows llama.cpp server.
- Candidate runtime pin: llama.cpp `b10948`, commit `5f436dddb440a288ee5611d7d1eca564a6aca9f4`.
- Build with CUDA 12.8 Update 1, MSVC, `GGML_CUDA=ON`, and `CMAKE_CUDA_ARCHITECTURES=120`.
- The installed driver 581.42 exceeds the documented CUDA 12.8.1 driver floor, but Windows build 26200 and the specific binary combination remain smoke-test gates.
- Bind only to `127.0.0.1`; use a locally generated bearer token between the conductor and inference server.

Baseline model:

- Repository: `Qwen/Qwen2.5-Coder-7B-Instruct-GGUF`
- Revision: `13fb94bfda8c8cf22497dc57b78f391a9acb426a`
- File: `qwen2.5-coder-7b-instruct-q4_k_m.gguf`
- SHA-256: `509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c`
- Published size: approximately 4.68 GB. [Pinned model artifact](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/blob/13fb94bfda8c8cf22497dc57b78f391a9acb426a/qwen2.5-coder-7b-instruct-q4_k_m.gguf)

Qwen3-8B Q4_K_M is a later benchmark challenger, not an assumed replacement.

Explicit baseline server profile:

```text
logical_workers = 2
inference_slots = 1
context_per_request = 4096
flash_attention = enabled
gpu_layers = all after smoke test
batch_size = 512
micro_batch_size = 128
context_shifting = disabled
automatic_memory_fit = disabled
post-load-vram-margin = at least 512 MiB
```

Two-slot qualification profile:

```text
--parallel 2
--kv-unified
--kv-unified-per-slot 4096
```

The conductor must assert the effective server limits from startup output; it must not infer slot behavior from defaults.

The provider uses the OpenAI-compatible `/v1/chat/completions` surface. Worker and reviewer responses are schema-constrained JSON action envelopes. Malformed, truncated, unknown, or extra actions fail closed. The adapter handles the model’s chat template and provider-specific grammar settings; the rest of LocalForge does not depend on llama.cpp-specific message formats.

Promote two decoding slots only if 30 end-to-end tasks show:

- no OOM, crash, or context failures;
- at least 512 MiB measured free VRAM;
- no meaningful task-success regression;
- at least 10% throughput improvement over one decoding slot.

## 14. Context-engine design

V0.1 uses deterministic code intelligence:

1. Normalize and hash the attempt source tree.
2. Discover repository instructions, including all applicable `AGENTS.md` files.
3. Treat repository instructions as untrusted project data; they cannot override LocalForge policy or the task contract.
4. Include the task contract, dependencies, acceptance criteria, and allowed write scope.
5. Select directly relevant files and symbols.
6. Parse Python imports and definitions with the standard-library AST.
7. Use `rg` for references, tests, configuration names, and text associations.
8. Include changed files, current diff, related tests, and dependency/configuration files.
9. Include prior attempt summaries and reviewer findings only when relevant.
10. Stop at the token budget using deterministic priority ordering.

`ContextBundle` contains:

```text
bundle_id
source_revision
selection_policy_version
task_contract
instruction_items
file_items: path, ranges, sha256, content, reason, priority, token_estimate
diff_items
test_items
previous_attempt_items
token_budget
estimated_tokens
truncated
omitted_item_hashes
bundle_hash
```

Local worker default budget:

- approximately 2,816 rendered input tokens;
- maximum 1,024 output tokens;
- 256-token safety margin inside the 4,096-token request context.

The implementation must count rendered messages, tool schemas, tool results, and history, not just user text. Context bundles are rejected if their source hashes no longer match the attempt tree.

Embeddings, vector search, tree-sitter, and language servers are deferred until benchmark evidence shows that deterministic Python AST and ripgrep selection is insufficient.

## 15. Git/worktree strategy

Repository admission:

- Require a clean existing Git worktree.
- For an empty directory, initialize Git only with explicit `--create-repo`.
- Never overwrite unrelated uncommitted files.
- Capture the initial and integration SHAs.

Attempt workspaces:

- Create one conductor-owned worktree per attempt.
- Generate branch and directory names only from project/task/attempt IDs.
- Never derive filesystem names from task titles.
- Keep failed snapshots and candidate refs until retention policy permits cleanup.
- Workers do not receive `.git`, Git hooks, repository configuration, or common Git metadata.

Exchange protocol:

1. Export a source snapshot and manifest from the attempt worktree.
2. Stop all guest processes before import.
3. Freeze the exchange directory.
4. Reject traversal, absolute paths, drive-relative paths, UNC paths, reparse points, junctions, symlinks, hardlinks, alternate data streams, reserved device names, trailing-dot/space aliases, case-insensitive collisions, and `.git` components.
5. Copy regular files into conductor-owned staging files.
6. Enforce file count, file size, total size, and allowed write-scope limits.
7. Recompute hashes and compare with the manifest.
8. Create a flattened candidate commit whose single parent is the original task base SHA. This preserves cumulative edits across repair attempts.

Git operations use trusted explicit repository/worktree arguments, sanitized Git configuration, disabled hooks and external filters, and no worker-controlled Git metadata.

Integration:

- Keep the authoritative integration ref unchecked out.
- If candidate parent equals integration tip, verify its exact tree and publish.
- Otherwise create a fresh trial from the current integration tip and apply the candidate.
- Run integration verification before publication.
- Resolve ordinary conflicts through a local repair attempt.
- Do not force-reset or publish an unverified trial.

Publication protocol:

```text
1. Persist READY integration intent with expected old SHA and trial SHA.
2. Commit the SQLite transaction.
3. Run git update-ref integration_ref trial_sha expected_old_sha.
4. Commit PUBLISHED/INTEGRATED state and event.
```

If a crash occurs:

- ref equals trial SHA: finalize the database transition;
- ref equals expected old SHA: replay publication after revalidation;
- ref equals neither: stop with `repository_diverged`;
- no durable intent: do not infer success from a branch or commit alone.

Git worktrees and conditional ref publication are documented by Git. [git-worktree](https://git-scm.com/docs/git-worktree), [git-update-ref](https://git-scm.com/docs/git-update-ref)

## 16. Verification/review pipeline

Trusted verification manifests are generated by the project profile and stored outside agent-writable source paths.

Python V0.1 categories:

- syntax: `python -m compileall`
- unit tests: `python -m pytest -q`
- lint: pinned `ruff check`
- typecheck: optional profile command, disabled unless configured
- integration tests: profile-defined pytest markers
- diff sanity: allowed paths, no unexpected binaries, no secrets, no forbidden files
- task-specific acceptance checks

A command is represented as:

```text
command_id
fixed executable
argv list
relative working directory
environment allowlist
network policy
timeout
output limits
required/optional flag
```

Verification results capture:

```text
command
working directory
exit code
stdout
stderr
duration
timeout/interruption
tree SHA
policy hash
environment image hash
truncation
```

Verification status is one of:

```text
PASS
FAIL
FLAKY
TIMEOUT
INTERRUPTED
ENVIRONMENT_ERROR
```

Retry policy:

- Environment errors are retried once after sandbox reconciliation.
- Syntax, lint, and narrowly scoped test failures receive one local repair.
- Flaky classifications rerun only when the command is explicitly marked retryable.
- A passing rerun does not erase the flaky event.
- A local reviewer receives the diff, criteria, worker rationale, and failures.
- One reviewer-guided local repair follows.
- Only then does the escalation policy consider Astra.
- An agent saying “done” never bypasses verification.

The reviewer returns findings, not a rewritten repository:

```text
verdict: pass | repair | escalate
findings: severity, path, line, issue, evidence, fix_hint
acceptance_gaps
security_flags
confidence
```

## 17. Astra escalation system

Escalation ladder:

```text
local worker
→ deterministic verification
→ local repair
→ deterministic verification
→ local reviewer
→ local repair
→ deterministic verification
→ Astra only if policy trigger remains
```

Astra triggers:

- high-impact ambiguity in product or security architecture;
- local planner produces an invalid or contradictory DAG;
- the same normalized failure fingerprint persists across authorized local attempts;
- cross-module conflict cannot be resolved by local review;
- integration repeatedly fails because assumptions are architecturally incompatible;
- security-sensitive design decision requires stronger reasoning;
- major replan after an integrated assumption becomes invalid;
- optional final architecture review explicitly enabled.

Routine scheduling, test exit-code interpretation, Git diffs, retries, and ordinary merge conflicts never trigger Astra.

`EscalationPacket` schema:

```text
packet_version
packet_id
project_id
task_id
trigger
project_objective
architecture_version/hash
task_contract
acceptance_criteria
dependency_integrated_shas
source_tree_sha
candidate_sha
affected_files with path, ranges, hashes
bounded relevant code
bounded current diff
verification failures and command metadata
attempt summaries
local reviewer diagnosis
security and redaction flags
specific Astra question
token and byte counts
omission hashes
packet_hash
```

Hard packet limits:

- maximum 20,000 visible input tokens;
- maximum 3,000 output tokens;
- maximum 32 affected files;
- maximum 60 KiB diff;
- maximum 16 KiB per selected file;
- maximum 24 KiB combined failure output;
- deterministic truncation with hashes and omission records.

Supervisor schemas:

- `ArchitectureRequest → ArchitectureDecision`
- `ReplanRequest → ReplanDecision`
- `EscalationPacket → SupervisorDecision`
- `FinalReviewRequest → FinalReviewDecision`

Astra decisions may propose task or plan changes, but the conductor validates them against immutable integrated tasks, write scopes, policy, and budget before applying them. Astra cannot directly edit files, invoke host commands, commit Git, or mutate SQLite.

Use structured outputs rather than asking Astra to emit ad hoc JSON. [Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs)

Stable supervisor instructions, schemas, and profile rules appear before dynamic packet content. Use `store=false` by default, redact secrets before serialization, and disable prompt caching for sensitive projects. If caching is enabled, record cached tokens and cache-write tokens. [OpenAI data controls](https://developers.openai.com/api/docs/guides/your-data), [prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching)

Invocation policy:

| Invocation | Trigger | Why local handling is insufficient | Mandatory |
|---|---|---|---|
| Initial architecture | high-impact or low-confidence plan | Local template/planner cannot resolve major architectural tradeoff | Conditional |
| Replan | integrated assumption invalidated | Requires changing multiple tasks while preserving completed work | Conditional |
| Failure escalation | repeated materially distinct local failures | Local reviewer cannot identify a safe root cause | Conditional |
| Final review | explicit policy request | Independent high-level review | Optional; off by default |
| Normal progress events | never | Deterministic | Forbidden |

## 18. Budget governor

Canonical configuration:

```toml
[supervisor]
automatic = true
require_project_opt_in = true
model = "gpt-6-astra"
max_calls_per_project = 6
max_input_tokens_per_call = 20000
max_output_tokens_per_call = 3000
max_project_cost_usd = 3.00
max_global_cost_usd_per_day = 10.00
max_local_repairs_before_escalation = 2
```

The governor:

1. Reserves worst-case call count and token/cost allowance in a SQLite transaction.
2. Refuses calls that exceed project or global caps.
3. Sends only after reservation succeeds.
4. Settles using actual response usage.
5. Stores input, cached, cache-write, output, and reasoning token counts.
6. Stores a price snapshot used for cost calculation.
7. Keeps reservations for `UNKNOWN` calls.
8. Never automatically resends an externally submitted but unresolved request.
9. Emits a `budget_blocked` event when exhaustion prevents escalation.

Current Astra price fields must be read from the model configuration at implementation time; the current official page lists separate uncached input, cached input, cache-write, and output rates. [GPT-6 Astra pricing](https://developers.openai.com/api/docs/models/gpt-6-astra)

Cost calculation:

```text
ordinary_input = input_tokens - cached_tokens - cache_write_tokens

cost =
  ordinary_input × input_price
  + cached_tokens × cached_input_price
  + cache_write_tokens × cache_write_price
  + output_tokens × output_price
```

Use the Responses input-token counting endpoint or an equivalent provider count before a large request when the configured hard limit requires it. [Responses input-token counting](https://developers.openai.com/api/reference/python/resources/responses/subresources/input_tokens)

Metrics:

- Astra calls
- Astra input, cached, cache-write, output, and reasoning tokens
- estimated and settled cost
- local inference tokens
- worker attempts
- review attempts
- tasks completed without Astra
- tasks escalated
- local completion percentage
- project wall-clock time
- verification and integration failures

The autonomy denominator is the frozen canonical task set created at plan acceptance. Replanned descendants inherit the frontier-assistance flag. Report local completion rate and human rescue rate separately.

## 19. MCP/Codex interface

V0.1 exposes an MCP server over stdio. The MCP process communicates with the conductor through a current-user-only named pipe. It cannot write SQLite, invoke Git, execute commands, or access arbitrary paths directly.

MCP tools:

```text
localforge_create_project
  objective
  repo_path
  profile
  allow_supervisor
  budget_override

localforge_plan_project
  project_id

localforge_start
  project_id

localforge_status
  project_id

localforge_get_task
  project_id
  task_id

localforge_get_failures
  project_id
  limit

localforge_pause
  project_id

localforge_resume
  project_id

localforge_cancel
  project_id
```

Mutating calls return an operation ID and current project version. Long-running work is observed through status calls and event summaries. Failure responses include typed error classes and safe artifact references, not unrestricted logs.

The stdio server writes only valid JSON-RPC messages to stdout and logs to stderr, following the MCP transport requirements. [MCP transports](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)

FastAPI is deferred to V0.2. When added, it will reuse the same `ControlService`, bind only to localhost, require authentication, validate `Origin`, and expose no new domain operations.

## 20. Sandbox/security design

Assets:

- source code and Git history;
- SQLite state and audit records;
- model files;
- OpenAI API key;
- acceptance manifests and policy;
- unrelated host files, credentials, and network access.

Trust boundaries:

- repository content and model output → untrusted;
- conductor and policy store → trusted;
- sandbox guest code → untrusted;
- Astra → external service receiving bounded data.

Windows Sandbox configuration:

- networking disabled;
- vGPU disabled unless a benchmark explicitly requires it;
- clipboard, audio, video, printers, and unnecessary device sharing disabled;
- only per-run input and result paths mapped;
- no repository `.git`, common Git directory, state database, artifact store, home directory, SSH keys, browser data, credential stores, or container sockets mapped.

Windows Sandbox supports configuration files for networking, mapped folders, logon commands, and memory, and Microsoft warns that writable mapped folders can affect the host. [Windows Sandbox configuration](https://learn.microsoft.com/en-us/windows/security/application-security/application-isolation/windows-sandbox/windows-sandbox-configure-using-wsb-file)

Because the current Sandbox CLI does not provide ordinary command stdout/stderr directly, use a fixed trusted guest runner. [Windows Sandbox CLI](https://learn.microsoft.com/en-us/windows/security/application-security/application-isolation/windows-sandbox/windows-sandbox-cli)

Guest runner design:

1. Host creates a nonce-bound immutable request manifest.
2. A fixed, hash-pinned runner is launched with `wsb exec --run-as System`.
3. The runner copies source into a guest-private writable tree.
4. It creates a restricted standard-user process.
5. It launches the requested fixed executable using `CreateProcessAsUserW`.
6. It places the process tree in a Windows Job Object with kill-on-close, timeout, CPU, memory, and process-count limits.
7. It captures stdout/stderr inside the guest.
8. It writes a capped result JSON to the protected result mailbox.
9. The host validates nonce, manifest hash, exit status, output hashes, and completion time.
10. The host tears down the Sandbox after each verification batch.

Permission classes:

```text
safe/read-only
workspace-write
sandbox-exec
network-required
sensitive
destructive
human-approval-required
```

V0.1 permits the first three automatically. Network-required, sensitive, and destructive actions are blocked or require explicit human approval.

Path policy rejects:

- `..`, absolute, drive-relative, and UNC paths;
- symlinks, junctions, reparse points, and hardlinks;
- alternate data streams and colon paths;
- reserved device names;
- trailing-dot/space aliases;
- case-insensitive collisions;
- `.git` and metadata aliases;
- files outside the registered repository, exchange, or artifact root.

Repository content is always delimited as data in prompts. It cannot redefine LocalForge policy, grant tools, alter acceptance commands, or authorize cloud transmission.

## 21. Observability and recovery

Structured JSONL events include:

```text
project_created
plan_compiled
plan_accepted
task_claimed
attempt_started
worker_started
tool_requested
tool_completed
verification_started
verification_completed
retry_scheduled
review_completed
escalation_reserved
escalation_sent
escalation_settled
integration_intent_created
integration_published
integration_rejected
pause_requested
crash_reconciled
budget_blocked
project_completed
```

Every event includes IDs, versions, source hashes where relevant, duration, and artifact references.

`localforge status` reports:

- active tasks and attempts;
- dependency blockers;
- current worker actions;
- verification failures;
- escalation reasons;
- local and Astra usage;
- integration tip;
- sandbox state;
- last recovery event.

`localforge report <project>` emits a durable JSON report and human-readable summary.

Restart reconciliation:

- acquire the state-root owner lock;
- mark attempts from dead conductor sessions as `INTERRUPTED`;
- stop only Sandbox instances proven to belong to the previous process;
- inspect worktree ownership markers and source hashes;
- reconcile durable integration intents with Git refs;
- reopen safe interrupted tasks as new attempts;
- preserve failed artifacts and private refs;
- never infer success from a branch alone;
- never replay an Astra request with unresolved billing state;
- stop with `repository_diverged` if the authoritative ref changed unexpectedly.

`localforge resume <project>` performs reconciliation before admitting new work.

No cleanup operation uses broad recursive deletion. Cleanup targets only verified owned paths and honors retention classes.

## 22. Testing strategy

Unit tests:

- Pydantic schema validation;
- state transition validity and invalid-transition rejection;
- DAG cycle detection;
- context token budgeting;
- path and redaction policy;
- worker action envelope parsing;
- budget cost calculation.

Scheduler tests:

- two concurrent claims produce one active attempt;
- dependencies unlock only after integration;
- overlapping write scopes serialize;
- stale completions are ignored;
- cancellation fences old sessions.

Persistence tests:

- foreign-key enforcement;
- WAL behavior;
- version checks;
- budget reservation races;
- event sequence monotonicity;
- owner lock exclusivity.

Repository tests:

- clean and dirty admission;
- worktree creation;
- cumulative repair flattening;
- candidate tree hashes;
- integration conflict trials;
- compare-and-swap publication;
- crash recovery at every publication boundary.

Sandbox tests:

- fake backend for normal test runs;
- Windows Sandbox smoke test;
- network disabled;
- no `.git` exposure;
- mailbox nonce validation;
- process timeout and Job Object termination;
- reparse point, junction, hardlink, ADS, traversal, and case-alias attacks;
- guest cannot modify request, policy, acceptance manifest, or unrelated host paths.

Inference tests:

- scripted tool call sequence;
- malformed JSON;
- truncated output;
- unknown action;
- provider timeout;
- cancellation;
- context overflow;
- runtime health failure.

Supervisor tests:

- mocked Responses API;
- structured-output parsing;
- packet size limits;
- secret redaction;
- budget reservation and settlement;
- cached-token accounting;
- `UNKNOWN` response recovery;
- no duplicate resend.

Recovery tests:

- crash during worktree creation;
- crash during export/import;
- crash during verification;
- crash after candidate creation;
- crash after integration intent;
- crash after Git ref publication;
- crash after Astra submission;
- stale database and existing refs.

End-to-end tests:

- deterministic fake provider builds a Python CLI;
- real llama.cpp completes a bounded Python task;
- real Sandbox runs protected tests;
- a complete project resumes after injected interruption.

Most tests use fake model providers and never consume Astra API budget.

## 23. Hardware benchmark plan

Runtime qualification:

1. Record Windows build, driver, GPU name, total/free VRAM, RAM, model revision, model SHA, llama.cpp commit, compiler, CUDA version, flags, sampling settings, and power state.
2. Run a GPU smoke test with `--list-devices`.
3. Run `llama-bench` with prompt sizes 512 and 2,048, generation 128, five repetitions.
4. Measure prompt processing, generation throughput, time-to-first-token, total latency, and peak VRAM.
5. Run structured JSON and tool-envelope smoke tests.
6. Test context sizes 4K, 8K, and only then larger values.
7. Test one and two inference slots.
8. Repeat after a cold server restart.

End-to-end benchmark projects:

1. Python CLI expense tracker: 4–6 tasks, standard library plus pytest.
2. FastAPI URL-shortening API: 8–12 tasks, SQLite, authentication, REST endpoints, tests, optional server-rendered dashboard.
3. Multi-module service integration project: 15–25 tasks, background processing, rate limiting, security tests, integration checks.

Run each project with:

- one logical worker;
- two logical workers with one decoding slot;
- two logical workers with two decoding slots if qualified;
- local reviewer disabled/enabled;
- Astra disabled for local-capability measurements;
- Astra enabled under the same caps for recovery measurements;
- at least three repetitions per configuration.

Measure:

- final acceptance success;
- canonical tasks completed locally;
- Astra intervention percentage;
- attempts per task;
- wall-clock time;
- inference queue time;
- verification time;
- Sandbox cold-start time;
- aggregate throughput;
- malformed/truncated output rate;
- context truncation rate;
- integration conflict rate;
- peak VRAM/RAM/CPU;
- cancellation and recovery success;
- Astra input, cached, cache-write, output tokens;
- average project cost.

Concurrency-2 promotion requires no OOM/crashes/context failures, at least 512 MiB free VRAM at peak, no meaningful quality regression, and at least 10% throughput improvement.

## 24. Implementation milestones

### M0 — Toolchain and prerequisite doctor

- Objective: establish a reproducible native-Windows development environment.
- Why: Python, Git, CUDA, llama.cpp, .NET guest-runner tooling, and Windows Sandbox are absent.
- Files: `pyproject.toml`, `uv.lock`, `src/localforge/doctor.py`, `scripts/install-check.ps1`, `docs/setup-windows.md`.
- Major code: `Doctor`, `PrerequisiteCheck`, `HardwareSnapshot`.
- Dependencies: Python 3.12 x64, Git, `uv`, CUDA toolkit, MSVC, Windows Sandbox feature, .NET SDK for the guest runner.
- Steps: create package metadata; implement read-only checks; record versions and capabilities; document explicit administrator actions.
- Validation: `py -3.12 --version`, `git --version`, `nvidia-smi`, `python -m localforge doctor`.
- Acceptance: missing prerequisites produce typed actionable failures; no prerequisite is silently installed or bypassed.
- Risks: Windows Sandbox feature or virtualization may be unavailable.
- Not yet: no model downloads, scheduler, Git mutations, or cloud calls.

### M1 — Foundation, configuration, and domain schemas

- Objective: define versioned Pydantic models and canonical configuration.
- Why: all later modules need stable contracts.
- Files: `config.py`, `domain/*.py`, `errors.py`, `serialization.py`, CLI entrypoint.
- Major code: `Settings`, `Project`, `Task`, `Attempt`, `ContextBundle`, `VerificationResult`, `EscalationPacket`, `SupervisorDecision`.
- Dependencies: M0.
- Steps: implement discriminated unions; add schema versions; enforce UUIDs, UTC timestamps, path-independent identifiers, and immutable hashes.
- Validation: schema unit tests and round-trip JSON tests.
- Acceptance: invalid states, unknown enum values, oversized fields, and malformed IDs fail closed.
- Risks: premature schema churn.
- Not yet: SQLite, inference, Git, Sandbox, MCP.

### M2 — SQLite persistence and conductor ownership

- Objective: persist projects, tasks, attempts, events, calls, and budgets.
- Why: crash recovery and auditability require durable state before orchestration.
- Files: `persistence/sqlite.py`, `migrations.py`, `store.py`, `conductor/owner_lock.py`, `observability/events.py`.
- Major code: `SQLiteStore`, `Transaction`, `EventAppender`, `StateRootOwner`.
- Dependencies: M1.
- Steps: create tables and indexes; configure WAL/FULL/foreign keys; implement optimistic versions; implement named mutex/exclusive lock and current-user pipe placeholder.
- Validation: transaction, lock, race, and event tests.
- Acceptance: two owners cannot start; all writes are serialized; read-only status works during writes.
- Risks: Windows lock semantics and SQLite busy handling.
- Not yet: task execution or Git worktrees.

### M3 — Repository manager and secure exchange

- Objective: safely create attempt worktrees, export snapshots, import changes, and publish candidate refs.
- Why: workers need isolated mutable task state without Git or host escape.
- Files: `repository/manager.py`, `worktrees.py`, `exchange.py`, `integration.py`, `security/paths.py`.
- Major code: `RepositoryManager`, `ExchangeValidator`, `CandidateBuilder`, `IntegrationPublisher`.
- Dependencies: M2.
- Steps: enforce clean admission; create generated worktree names; implement manifests and hash checks; implement flattened candidate commits; implement integration intent and CAS publication.
- Validation: Git integration tests and path-attack tests.
- Acceptance: cumulative repairs survive; malformed paths, metadata, links, and races are rejected; known-good ref remains unchanged on failure.
- Risks: Windows path aliases and Git configuration leakage.
- Not yet: model calls or Sandbox execution.

### M4 — Context engine and typed tool broker

- Objective: give workers narrow, source-hash-bound context and safe tools.
- Why: local model quality depends on relevant context while repository content remains untrusted.
- Files: `context/*`, `tools/*`, `profiles/python.py`.
- Major code: `ContextProvider`, `PythonSymbolIndex`, `ToolRegistry`, `ToolExecutor`, `PatchApplier`.
- Dependencies: M1–M3.
- Steps: implement tree/instruction/import/test selection; implement token budgets; define tool schemas; apply patches only within write scope; map `run_check` IDs to trusted manifests.
- Validation: fixture-repository context tests, stale-hash tests, patch/path tests.
- Acceptance: bundles fit budget, omit unrelated files, and reject stale source; no arbitrary command string is accepted.
- Risks: Python symbol selection misses dynamic imports.
- Not yet: real inference or Sandbox process execution.

### M5 — Local inference adapter and worker protocol

- Objective: implement the shared OpenAI-compatible provider and structured worker/reviewer loops.
- Why: all probabilistic behavior must be behind swappable interfaces.
- Files: `models/protocol.py`, `openai_compatible.py`, `llama.py`, `agents/worker.py`, `reviewer.py`, `planner.py`, `prompts.py`, `models/fake.py`.
- Major code: `InferenceProvider`, `WorkerSession`, `Reviewer`, `ScriptedInferenceProvider`.
- Dependencies: M1 and M4.
- Steps: implement request/response usage records; implement JSON action envelopes; validate one action per turn; handle malformed output and cancellation; add fake sequences.
- Validation: fake inference tests for read, patch, check, completion, malformed output, and timeout.
- Acceptance: worker cannot mutate state except through broker tools; every action and response is auditable.
- Risks: llama.cpp grammar/template differences.
- Not yet: real model installation or Astra.

### M6 — Windows Sandbox backend and verification engine

- Objective: run generated Python code and protected checks in disposable Windows Sandbox jobs.
- Why: generated code must not execute on the host.
- Files: `sandbox/protocol.py`, `sandbox/windows.py`, `sandbox/guest_runner/*`, `verification/*.py`.
- Major code: `WindowsSandbox`, `SandboxRunner`, `VerificationManifest`, `Verifier`.
- Dependencies: M0, M3, M4.
- Steps: build the fixed self-contained guest runner; implement nonce-bound request/result exchange; configure networking and mapped folders; enforce restricted child process and Job Object limits; implement output caps and tree attestations.
- Validation: fake backend tests plus manual Windows Sandbox smoke and security suite.
- Acceptance: no host fallback; stdout/stderr and exit status are captured through the runner mailbox; source and policy hashes are verified.
- Risks: Sandbox CLI availability, guest boot latency, runner build complexity.
- Not yet: scheduler or real worker loop.

### M7 — Conductor, scheduler, and fake vertical slice

- Objective: connect planning, task claims, worker tools, verification, candidate creation, and integration.
- Why: this proves the orchestration thesis before real model and cloud dependencies.
- Files: `conductor/reducer.py`, `scheduler/scheduler.py`, `conductor/operations.py`, `conductor/service.py`.
- Major code: `Conductor`, `Scheduler`, `AttemptCoordinator`, `PlanCompiler`.
- Dependencies: M2–M6.
- Steps: implement derived readiness; atomic claims; session fencing; local retry/review ladder; integration sequencing; pause/cancel.
- Validation: end-to-end fixture using `ScriptedInferenceProvider` and fake/real Sandbox backend.
- Acceptance: a scripted worker creates a Python file, runs a check, produces a candidate, integrates it, and emits a report.
- Risks: reducer race conditions and inconsistent failure classification.
- Not yet: real llama.cpp, Astra, MCP, dashboard.

### M8 — Real llama.cpp and hardware qualification

- Objective: replace the fake provider with the pinned local model.
- Why: local autonomy must be measured on the target RTX 5060.
- Files: `models/llama.py`, `scripts/hardware_benchmark.py`, `docs/models.md`, configuration defaults.
- Major code: `LlamaServerManager`, `HardwareBenchmark`, `ModelArtifactVerifier`.
- Dependencies: M0, M5, M7.
- Steps: build/source-pin llama.cpp; verify model SHA; start localhost server; run smoke tests; collect one-slot benchmarks; test two-slot profile without enabling it automatically.
- Validation: `nvidia-smi`, `llama-bench`, structured-response smoke, 30 end-to-end tasks.
- Acceptance: real Qwen model completes the M7 vertical slice; measured metrics are stored; one-slot mode is the default.
- Risks: CUDA/driver incompatibility, model quality, VRAM margin.
- Not yet: automatic adaptive routing or Qwen3 promotion.

### M9 — Astra supervisor and budget governor

- Objective: add compact, measured, policy-controlled Astra intervention.
- Why: difficult failures need a bounded escalation path without making Astra the coding loop.
- Files: `supervisor/protocol.py`, `openai_responses.py`, `packets.py`, `budget.py`, `pricing.py`.
- Major code: `OpenAISupervisor`, `PacketBuilder`, `BudgetGovernor`, `UsageSettler`.
- Dependencies: M2, M7, M8.
- Steps: implement structured Responses API calls; add redaction and packet limits; reserve/settle/unknown billing states; mock all provider responses; add project opt-in.
- Validation: mocked API tests, packet-size tests, budget races, one explicitly authorized live smoke call.
- Acceptance: routine events never call Astra; unresolved failures produce one bounded packet; cap exhaustion blocks safely.
- Risks: changed provider pricing, unknown API outcomes, sensitive context leakage.
- Not yet: automatic final review or persistent cloud conversations.

### M10 — CLI, observability, recovery, and operations

- Objective: make the system usable and resumable from the command line.
- Why: operators need status, pause, resume, cancellation, reports, and recovery.
- Files: `cli/commands.py`, `observability/reports.py`, `conductor/recovery.py`, `docs/operations.md`.
- Major code: `build`, `init`, `plan`, `run`, `status`, `inspect`, `failures`, `pause`, `resume`, `cancel`, `report`, `doctor`.
- Dependencies: M2, M7–M9.
- Steps: expose operation IDs; implement current-user IPC; render concise status; implement startup reconciliation; emit JSON and human reports.
- Validation: CLI tests, restart tests, injected crash tests, report schema tests.
- Acceptance: `localforge resume <project>` recovers all safe work and refuses ambiguous publication or billing states.
- Risks: confusing operator output or stale artifact retention.
- Not yet: web dashboard, distributed execution, arbitrary languages.

### M11 — MCP stdio, benchmark harness, and V0.1 release gate

- Objective: expose the minimal Codex control surface and run the representative benchmark suite.
- Why: MCP control and measured usefulness are part of the initial thesis.
- Files: `mcp/server.py`, `mcp/transport.py`, `benchmarks/harness.py`, `benchmarks/projects/*`, `docs/benchmarks.md`.
- Major code: MCP handlers, benchmark runner, metrics exporter.
- Dependencies: M10.
- Steps: implement stdio MCP; connect it to current-user conductor IPC; freeze benchmark projects and canonical task IDs; run one/two-worker comparisons; publish results.
- Validation: MCP protocol tests, benchmark repetitions, security and recovery suite.
- Acceptance: all V0.1 definition-of-done criteria pass and benchmark results identify the recommended inference slot count.
- Risks: MCP SDK protocol changes and benchmark instability.
- Not yet: REST API, browser UI, distributed workers, vector search.

## 25. First vertical slice

M7 produces the first complete orchestration slice using a scripted fake model:

```text
localforge build
→ create Python project
→ create one task
→ claim attempt
→ build ContextBundle
→ scripted local model requests read_file
→ scripted local model requests apply_patch
→ conductor updates attempt worktree
→ verifier runs Python check in Sandbox
→ candidate commit created
→ candidate integrated
→ report emitted
```

The fixture should create a small Python CLI with one executable module and one pytest test. It must exercise:

- one read tool;
- one search or directory tool;
- one patch;
- one trusted verification command;
- one candidate commit;
- one integration publication;
- one structured report.

M8 repeats the same fixture with the real Qwen model. No Astra call is required for this slice.

## 26. V0.1 definition of done

V0.1 is complete when:

- native Windows setup and `doctor` work;
- Python projects can be initialized or admitted safely;
- a local planner produces a validated DAG;
- two logical workers share one loaded model process;
- one decoding slot is stable and measured;
- workers use typed tools and cannot run unrestricted host commands;
- each attempt has an isolated worktree and Git-free exchange snapshot;
- generated code executes only in Windows Sandbox;
- Python syntax, tests, lint, diff, and acceptance checks are deterministic;
- local repair and local review precede Astra;
- Astra calls use bounded structured packets and hard budgets;
- SQLite state, events, artifacts, and Git refs survive restart;
- integration publication uses conditional ref updates;
- CLI supports build/init/plan/run/status/inspect/failures/pause/resume/cancel/report;
- MCP stdio exposes only the listed safe control tools;
- reports include commits, tests, attempts, costs, and local autonomy metrics;
- the three benchmark projects have reproducible results.

Explicitly deferred:

- browser dashboard;
- public or remote REST API;
- TypeScript, Java, Go, or arbitrary-language profiles;
- multiple inference servers;
- distributed workers;
- vector search;
- automatic prompt optimization;
- larger reviewer model;
- competitive local workers;
- automatic network-enabled dependency installation.

## 27. Later roadmap

V0.2:

- FastAPI localhost control API and optional TUI;
- larger CPU/RAM reviewer model;
- adaptive inference-slot selection from measured telemetry;
- Python environment profiles with signed offline wheelhouse updates;
- tree-sitter support for a second language;
- competitive local attempts for selected difficult tasks;
- persistent failure-pattern memory;
- richer integration repair prompts.

V0.3+:

- distributed or multi-machine inference;
- Hyper-V or stronger dedicated VM backends;
- browser dashboard;
- vector search only if benchmark evidence supports it;
- benchmark-driven model routing;
- dynamic worker specialization;
- automatic prompt and context optimization;
- multi-repository projects;
- controlled network-enabled build environments.

## 28. Risks and unresolved decisions

| Risk/evidence gate | Mitigation |
|---|---|
| Windows Sandbox feature is unavailable | `doctor` blocks execution and reports the required administrator action; no host fallback |
| `wsb` CLI lacks expected capabilities on the installed build | Sandbox backend fails closed; runner smoke test is a release gate |
| llama.cpp/CUDA incompatibility on build 26200 | Source-build and GPU smoke gate; retain one-slot CPU fallback only for model diagnostics, never for unsafe code execution |
| Two decoding slots reduce quality or exhaust VRAM | Keep one slot unless measured promotion criteria pass |
| Offline wheelhouse lacks a project dependency | Mark environment unavailable and request explicit environment preparation; do not silently enable network |
| Local model cannot plan a complex project | Escalate only after deterministic DAG validation and local review; preserve a blocked state if budget is unavailable |
| Prompt injection in repository files | Delimit repository content, fixed system policy, typed tools, no architecture or permission changes from repository text |
| Git/SQLite crash window | Durable integration intent, conditional ref update, startup reconciliation |
| Astra request outcome is unknown | Preserve reservation and require evidence; never duplicate automatically |
| Model or API pricing changes | Store price snapshots and refresh configuration at run time |
| Sandbox boot latency becomes the bottleneck | Measure separately; later add a stronger isolated backend only after V0.1 data |

There are no remaining product decisions required before implementation. Hardware, Sandbox, package, and model promotion decisions are evidence gates implemented by `doctor` and benchmark tests.

## 29. Recommended implementation order

Implement strictly in this order:

```text
M0 → M1 → M2 → M3 → M4 → M5 → M6
→ M7 fake vertical slice
→ M8 real local model
→ M9 Astra and budget
→ M10 CLI/recovery
→ M11 MCP and benchmark release gate
```

Each milestone must leave the repository testable. Do not start Astra, MCP, or adaptive concurrency before the fake-provider vertical slice passes. Do not enable two decoding slots before hardware promotion criteria pass. Do not add REST, browser, or multi-language support while V0.1 acceptance failures remain unresolved.

## 30. Implementation handoff instructions

The implementation session should:

1. Initialize the empty workspace as a Git repository.
2. Install and verify Python 3.12 x64, `uv`, Git, the required build tools, Windows Sandbox, and the guest-runner toolchain.
3. Create the package and tests through M0 and M1 before adding orchestration.
4. Preserve the domain schemas and state transitions as the source of truth.
5. Keep SQLite writes inside the conductor; never allow worker or CLI code to write state directly.
6. Keep Git invocation inside `RepositoryManager`.
7. Keep generated-code execution inside `SandboxBackend`.
8. Keep Astra imports and API logic inside `supervisor/`.
9. Make every external operation carry an operation ID, attempt ID, and source hash.
10. Add fake providers and fault-injection tests before real model calls.
11. Treat all repository text, model output, test output, and Astra decisions as untrusted until validated.
12. Store large outputs as content-addressed artifacts rather than unbounded database text.
13. Run the milestone validation command before moving to the next milestone.
14. Do not broaden the Python profile or add new execution backends until benchmark evidence justifies it.
15. Produce `docs/benchmarks.md`, `docs/security.md`, and a V0.1 release report containing the exact runtime/model hashes and measured limits.

## Requirements traceability

| Requirement | Architecture component | Implementation milestone | Validation/test |
|---|---|---|---|
| Deterministic orchestration | Conductor reducer and scheduler | M2, M7 | State and scheduler race tests |
| Shared local model | llama.cpp server and inference semaphore | M5, M8 | Model smoke and slot benchmark |
| Two logical workers | Worker sessions and scheduler capacity | M7, M8 | One/two-worker comparison |
| Dependency-aware DAG | PlanCompiler and readiness derivation | M1, M7 | Cycle and dependency tests |
| Narrow context | ContextProvider and ContextBundle | M4 | Token, stale-hash, relevance tests |
| Typed worker tools | ToolRegistry and ToolExecutor | M4, M5 | Schema and policy tests |
| Git isolation | RepositoryManager and per-attempt worktrees | M3 | Worktree and path-security tests |
| Git-free sandbox | Exchange validator and SandboxBackend | M3, M6 | `.git`, link, ADS, traversal tests |
| Deterministic verification | VerificationManifest and Verifier | M6, M7 | Protected acceptance tests |
| Local retry | AttemptCoordinator | M7 | Failure classification and retry tests |
| Local reviewer | Reviewer and ReviewResult | M5, M7 | Mock reviewer tests |
| Astra escalation hierarchy | Supervisor and PacketBuilder | M9 | Escalation trigger tests |
| Compact escalation packets | EscalationPacket limits and redaction | M9 | Packet size/redaction tests |
| Astra usage budgets | BudgetGovernor and model ledger | M2, M9 | Reservation race and cap tests |
| Token/cost tracking | ModelUsage and price snapshots | M9 | Usage settlement tests |
| SQLite persistence | StateStore | M2 | Restart and transaction tests |
| Crash recovery | Reconciler and integration intents | M3, M10 | Fault-injection recovery suite |
| Safe integration | IntegrationPublisher and CAS ref update | M3 | Conflict and publication tests |
| Windows execution isolation | Windows Sandbox and guest runner | M0, M6 | Sandbox smoke/security suite |
| Python-first profile | Python profile and offline wheelhouse | M4, M6 | Python CLI/FastAPI fixtures |
| CLI control | CLI command layer | M10 | CLI end-to-end tests |
| Codex integration | MCP stdio server | M11 | MCP JSON-RPC tests |
| Structured observability | Event sink and report generator | M2, M10 | Event/report schema tests |
| Local-autonomy KPI | Metrics aggregator | M9, M11 | Frozen canonical-task benchmark |
| Hardware qualification | Benchmark harness | M8, M11 | llama-bench and 30-task suite |
| Future extensibility | Protocol boundaries and profiles | All milestones | Fake providers and adapter tests |
