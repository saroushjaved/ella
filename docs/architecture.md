# Unified architecture

ELLA has two independently buildable components in one repository.

## Desktop and knowledge library

The repository root contains the existing Qt/QML application. Its C++ services own catalog persistence, extraction/indexing, search, notes, optional components, packaging, and the desktop UI. Its build remains CMake-based and the executable remains `appSecondBrain` for compatibility.

## Internal execution engine

`engine/` contains the Python package `localforge`. It owns deterministic orchestration, durable execution state, repository/worktree operations, typed agent tools, verification, sandbox boundaries, model-provider interfaces, recovery, CLI, and MCP surfaces. It retains its own `pyproject.toml`, lockfile, tests, scripts, and detailed historical handoffs.

## Desktop execution boundary

The first integration slice is a deterministic fake endpoint owned by the desktop process. `ExecutionService` communicates asynchronously over private standard I/O pipes using the versioned, bounded contract in [ADR 0001](decisions/0001-desktop-engine-boundary.md). UI, transport/lifecycle, protocol validation, and simulation behavior remain separate. The endpoint exposes no shell or filesystem operations and performs no inference or mutation.

The production adapter preserves the UI-facing contract and bridges it to LocalForge's current-user authenticated named pipe and durable operation model. Configuration fixes one existing state root and project UUID before process launch; UI frames cannot select repositories, projects, commands, plans, or paths. Health is read-only, run/resume requires an explicit per-run confirmation, cancellation uses the current durable project version, and progress comes from bounded status reports. The bridge never starts a conductor or initializes a project. It does not import from the historical Handler checkout or bypass conductor security boundaries.

ELLA settings may persist validated state/assets/config paths and the project UUID. The lifecycle action launches a fixed Python module with an argument vector—never a shell string—and does not create a state root, project, or plan. ELLA tracks the exact `QProcess` it starts and may stop only that owned child; an already-running external conductor remains outside desktop process ownership. Shutdown drains the bridge and terminates any ELLA-owned conductor without enumerating unrelated processes.

Project discovery is a read-only conductor operation over the same authenticated pipe. It returns at most 100 records containing only project ID, lifecycle status, version, profile, and update time. Objectives, repository paths, plans, events, attempts, model content, and operational artifacts are excluded. The desktop accepts an interactive project selection only if its UUID appeared in the latest authenticated result set; it never opens LocalForge SQLite directly.

Real-run authorization is version-bound. The bridge returns a correlated snapshot containing the selected project ID, status, durable version, and bounded task counts. ELLA enables confirmation only for runnable `ready` or `paused` snapshots and sends the captured version with `start`. The bridge reads status again immediately before mutation and rejects `stale_confirmation` if the durable version differs. Refresh, reconnect, project selection, timeout, failure, and run submission clear the prior snapshot and confirmation.

Runnable snapshots are watched only while idle. The desktop reuses the bounded `prepare` request every two seconds, permits only one snapshot request in flight, and does not emit UI changes for identical responses. A changed version/status/run-eligibility value, invalid response, timeout, bridge disconnect, configuration change, or mode change clears the snapshot; this watch improves feedback but never replaces the submission-time version fence.

The desktop integration test seeds a temporary project through `ControlService` `init` plus a supplied reviewed plan, launches the real conductor process, and uses the actual named-pipe bridge. It obtains a runnable snapshot, changes the fixture version through authenticated cancellation, and verifies the stale snapshot cannot submit `run`/`resume`. The fixture performs no inference, worker/reviewer call, sandbox/VM work, generated-code execution, or mutation outside its temporary roots.

Large or machine-specific assets—VM disks, model weights, live databases, qualification trees, and operational logs—remain external and must be supplied through explicit configuration rather than committed paths.

## Conversational assistant boundary

[ADR 0002](decisions/0002-assistant-trust-and-persistence.md) defines the Core Assistant v1 trust and persistence model. The desktop owns retrieval, citations, conversation state, memory approval, and execution drafts. The future assistant subprocess receives only bounded context selected by the desktop and has no database, filesystem, shell, or LocalForge control authority. Assistant state is stored in schema version 3 and is included in full backups plus the structured knowledge export.

`AssistantService` now owns a deterministic fake assistant endpoint over private inherited pipes. Its separate versioned protocol proves bounded prompts/excerpts/memories, ordered streaming, citation allow-listing, cancellation, timeout, malformed response, disconnect, and shutdown behavior before any inference provider is connected. The service is available to QML but no assistant product surface or real provider is enabled yet.

Configured inference uses `localforge.integration.assistant_engine` behind the same contract. Local mode is restricted to loopback OpenAI-compatible chat completions; cloud mode has a fixed OpenAI Responses URL and receives its DPAPI-protected credential only through the owned child environment. Provider output must be strict grounded-answer JSON. Selection never falls back, and neither adapter gains retrieval, persistence, filesystem, shell, or execution authority. Tests inject transports and perform no network requests.

`AssistantRepository` is the desktop-owned grounding and persistence boundary. It performs deterministic FTS5 passage retrieval, caps and hashes every excerpt, creates user/pending-assistant message pairs transactionally, and revalidates each cited passage and hash before committing a terminal answer. `AssistantCoordinator` connects that boundary to `AssistantService`; provider failures and cancellation persist terminal turns, while simulation is unavailable in the product coordinator and exists only as an explicitly enabled offline test seam.

The dedicated QML Assistant page consumes only `AssistantCoordinator` and validated `AssistantService` state. It exposes durable conversation history, streamed output, cancellation, and citation links back into the existing Reader. Settings is the sole UI for explicit loopback-local or fixed-destination cloud configuration; credentials are write-only and never returned to QML.

Assistant memory has a separate explicit promotion lifecycle. A user writes a bounded suggestion tied to a completed assistant message, then separately approves or rejects it. Only approved, active memories are retrieved (newest ten, bounded by the assistant protocol); users can edit or soft-delete them. Provider/model output has no protocol field or repository method that can approve memory directly.

Assistant intent routing is an explicit user-selected enum (`assistant` or `execution`), not a model decision or text heuristic. Execution intent creates only a bounded draft linked to a completed assistant message. A one-time handoff copies the objective into the existing Execution page; it neither calls LocalForge nor supplies confirmation. Real execution continues to require that page's fresh authenticated project/version snapshot and per-run user authorization.

Assistant lifecycle activity stores only bounded state names, safe identifiers, provider mode, citation counts, and error codes. It excludes prompts, excerpts, memory text, credentials, and raw answers, and is visible from the Assistant page. On startup, the desktop atomically marks orphaned pending/streaming assistant messages as interrupted with `app_restart`, records a redacted recovery event, and preserves the partial conversation for inspection.

## Assistant delegation and request recovery

The desktop owns a llama.cpp subprocess in managed local and Hybrid modes. Run scripts/setup-local-qwen.ps1 from a Windows checkout to install the pinned Qwen3.5 9B Q4 model and Vulkan server under tools/local-ai. Use -VerifyOnly to check existing downloads. At launch, ELLA selects 33 layers on Vulkan0 with at least 6144 MiB of free NVIDIA memory, 24 layers from 4608 MiB, and CPU inference below that or if detection fails. ELLA_QWEN_GPU_LAYERS overrides this choice from 0 to 33. These defaults were measured on the single RTX 5060 desktop. Each launch chooses a new loopback port and authentication token. The local transport disables proxies and redirects. The desktop stops the server on disconnect, mode change, timeout recovery and normal shutdown.

In Settings, Qwen + Astra offers local-only processing or explicit Hybrid consent. Hybrid requires the Codex CLI signed in with ChatGPT. The CLI receives the question for planning and the question and draft for review. Each invocation uses a temporary working directory, an ephemeral session and a strict output schema. ELLA disables shell tools, apps, plugins, hooks, web search and configured MCP servers for the request. Authentication stays in Codex. If the account is unavailable the turn fails without switching providers.

Qwen receives retrieved excerpts, approved memories and the plan locally. The engine validates citation IDs before review and blocks copied full records and long matching passages. A draft may still contain private facts and short quotations. Astra assesses responsiveness without access to the evidence. After a rejected review the worker gets one correction. Qt validates citations against the library before saving the answer. The existing database records cloud involvement on the conversation and hybrid on the completed message.

Hybrid sends request-correlated progress events for preparing, planning, drafting, reviewing and revising. Only accepted answers enter the existing chunk and terminal protocol. The liveManagedAnswer Qt test uses an isolated synthetic database. Set ELLA_LIVE_MANAGED_TEST to local or hybrid to opt in for that test. The hybrid test uses the signed-in account.

The desktop restarts a stalled Assistant subprocess after recording the failed request. It never resubmits that request. Simulation supports idle_timeout to stop after one chunk. Environment overrides ELLA_ASSISTANT_HANDSHAKE_MS, ELLA_ASSISTANT_FIRST_MS, ELLA_ASSISTANT_IDLE_MS, ELLA_ASSISTANT_OVERALL_MS and ELLA_ASSISTANT_CANCEL_MS accept positive milliseconds up to 3600000.

## Phase 1 assistant conversation

The version 1 assistant wire contract negotiates assistant-turn-options. A supplied options object carries effective intent, permitted route, bounded history and style. Legacy turns retain the grounded path. Chat accepts no citations. Library validates supplied citation IDs at the provider, service and repository boundaries. The execution protocol remains independent.

The new desktop route keeps Library, history and memory turns local. Eligible standalone Chat in a consented Hybrid profile can delegate planning and review. Direct Cloud is limited to eligible standalone Chat. Hybrid can fall back to local generation on provider failure within the desktop deadline. Stored routing metadata contains decisions and provider identifiers.
