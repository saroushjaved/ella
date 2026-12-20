# ELLA Development Context

Updated 2026-12-20. For the current master implementation, start with [SESSION_HANDOFF](docs/SESSION_HANDOFF.md) and the [implementation report](docs/implementation-report.md). The development branch is `codex/ella-unified-workspace`. Prior live and release evidence cannot be transferred to this build. Phase 12 began with [local Qwen personal-assistant validation](docs/phase-12-local-qwen.md). All remaining scenarios were exercised. Read [the results](docs/phase-12-scenarios-2-8.md) before retrying the failed or blocked checks.

## Canonical workspace

- Repository: `D:\003-Work\002-Ella\ella_v1`
- Base branch: `main`
- Migration records live in `docs/migration/`. The former Handler workspace is unnecessary for development.
- Desktop: C++17, Qt/QML 6.11.1, MinGW 13.1, SQLite
- Engine: Python 3.12 package `localforge` under `engine/`
- Historical executable name `appSecondBrain` must remain for compatibility.

Read `AGENTS.md` before changing the repository. Preserve local-first behavior, explicit authority boundaries, deterministic offline tests, provider abstraction, and durable evidence. Do not run inference, paid APIs, benchmark controllers, VM provisioning, production operations, push, or deployment without explicit authorization.

## Product state

ELLA is one local-first Windows personal-assistant product with three major areas:

1. **Research library:** watched folders, extraction/indexing, keyword and optional semantic search, previews, annotations, favorites, collections, notes, and backup/restore.
2. **Grounded Assistant:** durable conversations, deterministic passage retrieval, bounded provider requests, citation validation, explicit memory approval, safe activity history, and guarded execution drafts.
3. **Execution Lab / LocalForge:** deterministic simulation plus a guarded adapter to an authenticated LocalForge conductor and an existing project.

Core Assistant v1 is implemented. The app can retrieve indexed passages, send bounded excerpts and approved memories to an explicitly selected provider, stream an answer, validate supplied citation IDs, re-read cited passages before persistence, reopen Reader locations, recover interrupted turns, and prepare a one-time execution draft. The model-facing process has no library database, filesystem, shell, memory-write, or execution authority.

LocalForge was tested without requiring an LLM through:

- `localforge.integration.fake_engine` for deterministic UI lifecycle scenarios.
- A real conductor/bridge fixture using a temporary Git repository and temporary LocalForge project to verify authenticated discovery, version-bound authorization, and stale-confirmation rejection without starting execution.
- The offline Python suite with scripted providers and fixtures.

This does **not** mean real LocalForge agent execution or live model repair quality is release-qualified. Engine M11 remains in progress and the release gate remains false.

## Recent implementation

The current branch includes:

- `8cd001c` — assistant persistence foundation
- `95f368f` — deterministic assistant boundary
- `d45a175` — explicit local/cloud provider adapters
- `45399ec` — grounded conversations and citation persistence
- `59c48b7` — dedicated Assistant page
- `7845aff` — reviewable memory
- `0ec728d` — guarded execution drafts
- `703e3f5` — recoverable activity/history
- `1f84879` — Core Assistant v1 acceptance documentation

Latest verified acceptance before the next cycle:

- Desktop: 6/6 CTest suites passed.
- Selected Python integration: 176 passed.
- Unified check: 1,280 engine tests passed with 8 documented environment-dependent skips and zero failures.
- Assistant page rendered offscreen at 1440x900.
- No provider inference, paid call, VM operation, real LocalForge run, push, or deployment was performed for Core Assistant v1 acceptance.

## Known issue reproduced in the UI

When a provider fails before producing the first answer chunk, the repository attempts to bind a null `QString` to `assistant_messages.content`, which is `NOT NULL`. The UI then reports:

```text
Persistence error: NOT NULL constraint failed: assistant_messages.content
```

The defect is in `AssistantRepository::terminateTurn` in `src/assistant/AssistantRepository.cpp`. Normalize null partial content to a non-null empty string before binding. Add a repository regression that begins a turn and terminates it as failed with `QString()`; assert terminal status, empty content, and the provider error code are durable.

The failed request visible in the screenshot also had a separate operational cause: ELLA was configured for `local · Qwen3.5-9B-Q4_K_M` at a loopback OpenAI-compatible endpoint, but no real model server was running.

## Approved next development cycle

### Goal

Deliver a 2–3 week Windows preview in which a nontechnical owner can install ELLA, index a document, set up a managed local model without terminal use, ask a question, receive a validated cited answer, reopen its source, restart the app, and repeat successfully.

### Product decisions

- Primary focus: real local Assistant readiness.
- Target user: nontechnical owner.
- Local setup: explicit in-app, on-demand runtime/model installation.
- Qualified baseline: Windows x64, NVIDIA GPU with 8 GB VRAM, 32 GB RAM.
- Default model: Qwen3.5 9B Q4_K_M.
- Runtime: pinned official CUDA 12.4 `llama.cpp` Windows build.
- Cloud: retain and fully qualify the fixed OpenAI provider.
- Cloud consent: per-provider disclosure that the question, bounded excerpts, and approved memories leave the device; consent is invalidated when provider settings change.
- Live cloud qualification: manual opt-in only, synthetic corpus, maximum total budget USD 5, never normal CI.
- Deliverable: reproducible Windows preview installer, Authenticode-signed when a certificate is supplied and clearly labeled unsigned otherwise.
- Model weights are an explicit first-run download, not bundled into the installer.

### Required work

1. **Assistant reliability**
   - Fix null failed-turn persistence.
   - Split handshake, first-token, idle, and overall timeouts.
   - Make cancellation close the real HTTP request.
   - Preserve partial content and expose stable error categories.
   - Distinguish child-process health from provider/server/model health.

2. **Managed local model**
   - Add a QML-facing `LocalModelService` for install state, progress, storage, verification, health, and owned start/stop/remove operations.
   - Use a versioned manifest containing pinned URLs, sizes, licenses, and SHA-256 hashes for `llama.cpp`, CUDA runtime files, and the Q4_K_M model.
   - Require download consent and perform GPU/RAM/disk preflight.
   - Support resumable temporary downloads, hash verification, atomic activation, cancellation, and cleanup of corrupt artifacts.
   - Start only ELLA's own `llama-server` on an available loopback port; never kill or replace an unrelated process.
   - Validate `/health` and `/v1/models`, then configure the existing local provider with exact model identity.
   - Keep manual loopback configuration under Advanced settings.

3. **Onboarding and cloud privacy**
   - Guide the user through source addition, indexing, provider choice, setup/consent, diagnostics, and first cited question.
   - Show download size, required storage, progress, verification, model loading, readiness, and actionable recovery.
   - Add cloud key replacement/removal, authentication validation, and the approved disclosure/consent state.
   - Send no library content during diagnostics or before cloud consent.

4. **Qualification and packaging**
   - Create a synthetic redistributable corpus with known answers and citation anchors.
   - Exercise local grounded answers, no-evidence behavior, citations, cancellation, timeouts, crash/restart, malformed output, evidence changes, persistence, and app restart.
   - Add a separately invoked OpenAI live qualification with explicit key/budget authorization and redacted evidence.
   - Package ELLA, Qt, and the Python assistant bridge; preserve user library data by default during uninstall and handle model removal separately.
   - Generate component hashes, build metadata, third-party notices/SBOM, and clean-install smoke-test evidence.

### Out of scope for this cycle

- Voice input/output.
- Adaptive multi-model catalog or automatic CPU fallback.
- New external tools, email/calendar/browser control, or proactive workflows.
- New autonomous authority or bypass of memory/execution confirmation boundaries.
- Broader LocalForge capability work or full M11 release qualification.
- Mobile/web clients.

## Interfaces and invariants

- Add `LocalModelService` properties/actions for managed installation, byte progress, storage path, verification, owned lifecycle, health, and removal.
- Extend `AssistantService.configuration` with managed/manual local mode, provider health, cloud consent state, and a stable error category. Never expose secrets or raw provider payloads to QML/logs.
- Preserve assistant protocol version 1 unless a wire-shape change is strictly necessary; if changed, version it and update both Qt and Python tests.
- Preserve explicit provider selection and no silent local/cloud fallback.
- Preserve deterministic desktop-owned retrieval and citation revalidation.
- Preserve explicit memory approval and one-time execution-draft handoff.
- A managed server must be owned by ELLA's `QProcess`; cleanup must never enumerate or terminate unrelated processes.
- Runtime/model artifacts, keys, logs containing content, databases, caches, and operational state remain outside Git.

## Acceptance gate

The cycle is complete only when:

- All offline desktop and engine suites pass.
- The provider-before-first-token failure is saved cleanly without a database error.
- A clean Windows install can download, verify, start, use, stop, restart, and optionally remove the managed model.
- A real local Qwen answer cites the synthetic indexed corpus and opens the correct source location.
- Cancellation and server crash do not leave a pending turn or orphan owned process.
- The opt-in OpenAI matrix passes within the USD 5 cap with consent and redaction verified.
- Installer/component hashes and smoke-test evidence are recorded.
- No uncategorized provider failure remains in the acceptance matrix.

## Standard commands

From the repository root:

```powershell
.\scripts\check.ps1 -Component Ella
.\scripts\check.ps1 -Component Engine
.\scripts\check.ps1 -Component All
```

Build/run entry point:

```powershell
cmake --build build-dev -j 4
.\build-dev\appSecondBrain.exe
```

Update root `progress.md`, `docs/roadmap.md`, and architecture/third-party documentation whenever repository-level state, runtime boundaries, or shipped components change.

## Paused setup note

A manual download of the official CUDA-enabled `llama.cpp` runtime was started and then explicitly stopped at the user's request. Treat anything under ignored `tools/local-ai` as incomplete and untrusted until sizes and SHA-256 hashes are verified against the pinned manifest. Do not assume a usable model or server is currently installed.
