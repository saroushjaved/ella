# Unified progress

## Unified workspace — 2026-12-20

Open the repository root for both the desktop and the engine. The original 468 Handler files matched the import manifest and every path is tracked under engine/. Keep the newer integrated versions. Use docs/roadmap.md for shared planning and engine/progress.md for historical qualification results.

The local engine now uses Python 3.12.12 inside ignored engine/.tools. On a new checkout, run uv sync --locked --dev from engine/. The assistant and ELLA protocol selection passed all 13 tests. Historical logs, databases and build evidence remain outside version control.

## Migration snapshot — 2026-11-15

Repository consolidation is implemented, and the first desktop-to-engine integration slice is implemented on `codex/ella-fake-engine-integration`.

- The existing Qt/QML application and Git history remain at the repository root.
- Handler source, tests, scripts, documentation, and dependency locks are under `engine/` as package `localforge`.
- Root instructions, architecture, roadmap, CI coverage, and `scripts/check.ps1` define one development workflow.
- The old `D:\003-Work\007-Agentic_Handler` directory remains intact as historical evidence and backup.
- A versioned, bounded JSON-lines subprocess contract connects the Qt execution service to a deterministic Python fake engine.
- The Execution lab shows availability, starts scenarios, streams ordered progress, cancels, and displays terminal results.
- Success, failure, cancellation, timeout, malformed response, and disconnect scenarios are deterministic and perform no real work.
- The Qt PDF 6.11.1 prerequisite is installed from the pinned, hash-verified archive; the desktop baseline builds and tests successfully.
- The manifest/tracked six-file difference is generated `localforge.egg-info` metadata, not omitted source/configuration.

Detailed engine history remains in `engine/progress.md` and `engine/implementation.md`. At migration time M11 is still `in_progress`, release acceptance is false, and source identity `4af7a64f84acb6de42a911c660bddfc675983a745915419945cab08c594fd81c` requires fresh native/operational qualification. Historical qualification remains attributed to the original source identities. Caller-local repair quality, profile promotion, and an eligible nine-trial cohort remain unresolved.

## Integration validation — 2026-11-15

- `./scripts/check.ps1 -Component Ella` from the repository root: exit 0; build succeeded; 3/3 Qt tests passed in 5.90 seconds after the integration (baseline before editing was 2/2 in 3.49 seconds).
- `engine/.venv/Scripts/python.exe -m pytest -q engine/tests/integration/test_ella_protocol.py`: exit 0; 7 passed in 0.12 seconds.
- `ctest --test-dir build-dev --output-on-failure -R ella_execution_service_tests`: exit 0; the desktop/fake-engine scenario suite passed in 3.71 seconds.
- `engine/.venv/Scripts/python.exe -m pytest -q` from `engine/`: exit 0; 1,259 passed, 8 skipped in 538.40 seconds. The skips remain the three unprepared pinned Ruff fixtures, four unbuilt fixed .NET guest-runner checks, and the known Windows symlink-privilege case.
- `./scripts/check.ps1 -Component All` from the repository root: exit 0; desktop build and 3/3 tests passed in 6.87 seconds, canonical import and CLI/MCP help passed, then 1,259 engine tests passed with the same 8 prerequisite skips in 539.78 seconds.
- The isolated import resolved to `engine/src/localforge/__init__.py`; 116 existing focused IPC/MCP tests passed in 0.82 seconds.

No inference, paid call, VM operation, generated-code execution, benchmark controller, or project mutation was performed. This milestone does not qualify engine M11 or resolve model repair quality.

## Next step

Core Assistant v1 implementation is complete. Keep real-provider qualification, cross-platform packaging, voice, external tools, and proactive workflows in their separately authorized roadmap scopes.

## Core Assistant recovery and acceptance — 2026-12-06

- Added startup recovery that atomically converts orphaned pending/streaming messages to `interrupted` with `app_restart`, preserving conversation history instead of retrying inference.
- Added user-visible assistant activity containing only safe state names, identifiers, provider mode, citation counts, and error codes. Prompts, excerpts, memory text, credentials, and raw answers are excluded and covered by a redaction test.
- Conversation messages, source/hash citations, memory provenance, and execution-draft provenance remain durable across backup/restore and are available for user inspection.
- Final combined acceptance: 6/6 desktop CTest suites passed in 22.68 seconds; 176 selected Python integration tests passed in 35.76 seconds.
- Repository-wide `scripts/check.ps1 -Component All`: 6/6 desktop suites passed and 1,280 engine tests passed with 8 documented environment-dependent skips in 603.91 seconds; zero failures.
- No inference, network provider request, paid call, VM operation, LocalForge run, generated-code execution, push, or deployment was performed during implementation or validation.

## Deterministic execution-draft handoff — 2026-12-06

- Added an explicit `assistant`/`execution` composer route; routing is a bounded user choice and never delegated to model output or inferred from untrusted text.
- Execution intent requires a completed assistant answer for provenance and creates only a durable draft. It makes no provider call and cannot contain a command or confirmation.
- A draft can be handed off once into the existing Execution page. The page labels it as untrusted draft input and still requires a fresh authenticated project/version snapshot plus explicit run confirmation.
- Focused repository/coordinator suites passed, including no-extra-provider-turn and repeated-handoff rejection; coordinator suite passed in 0.78 seconds.
- Full desktop regression: 6/6 CTest suites passed in 23.13 seconds.

## Reviewable assistant memory — 2026-12-06

- Added user-authored memory suggestions tied to completed assistant answers; suggestions remain excluded from prompt context until separately approved.
- Approval/rejection is transactional. Approved memories are bounded, editable, soft-deletable, provenance-linked, and the newest ten active records are supplied to later assistant requests.
- Added Assistant-page controls to write a suggestion, review pending items, and edit or delete approved memories.
- The provider protocol has no memory-write result, and the model-facing process has no repository access, so output cannot promote itself into durable memory.
- Focused repository/coordinator suites: 2/2 passed in 0.57 seconds.
- Full desktop regression: 6/6 CTest suites passed in 22.53 seconds.

## Dedicated Assistant experience — 2026-12-06

- Added the Assistant navigation destination with durable conversation history, grounded empty state, streamed response display, cancellation, terminal errors, and citation buttons that reopen the exact Reader location.
- Added explicit local/cloud provider controls to Settings. Cloud secrets remain write-only; QML sees only whether a protected credential exists.
- The composer stays disabled until a real provider is explicitly configured and ready, and questions without indexed evidence fail before provider dispatch.
- Added accessible names, keyboard submission, provider setup guidance, and bounded responsive layouts.
- Qt QML cache compilation passed, and the offscreen 1440×900 runtime render completed successfully with the complete composer and setup state visible.
- Full desktop regression: 6/6 CTest suites passed in 22.62 seconds.

## Grounded retrieval and conversation persistence — 2026-12-06

- Added deterministic desktop-owned FTS5 passage retrieval with bounded excerpts, stable ordering, source titles, passage ordinals, and SHA-256 evidence hashes.
- Added transactional conversation turns: the user message and pending assistant message are durable before provider dispatch; success, failure, and cancellation reach a terminal stored state.
- Citation commits re-read the indexed passage and reject unknown, duplicate, removed, or changed evidence atomically before saving an answer.
- Added the coordinator used by QML, while keeping product simulation disabled and real-provider selection explicit.
- Focused repository/lifecycle suites: 2/2 passed in 3.95 seconds.
- Offline retrieval-to-protocol-to-persistence integration: passed in 0.43 seconds.
- Full desktop regression: 6/6 CTest suites passed in 22.09 seconds.
- Full selected Python integration regression: 176 passed in 30.71 seconds.

## Explicit assistant providers — 2026-12-04

- Added a loopback-only OpenAI-compatible local adapter and a cloud adapter fixed to the OpenAI Responses endpoint; both require strict JSON answers and supplied citation IDs.
- Provider selection is explicit (`simulation`, `local`, or `cloud`). Failure is terminal and never triggers fallback or changes destination.
- Cloud API keys are protected with the existing Windows DPAPI boundary, omitted from configuration properties, passed only to the owned child environment, and removed there after startup.
- Added injected bounded HTTP transport tests for destination, credential, identity, output-shape, unknown/duplicate citations, and no-fallback behavior. No network or model call was made.
- Offline assistant protocol/provider suites: 12 passed in 0.16 seconds.
- Focused Qt assistant configuration/lifecycle suite: passed in 3.94 seconds.
- Full desktop regression: 4/4 CTest suites passed in 22.21 seconds.
- Full selected Python integration regression: 176 passed in 30.56 seconds.

## Deterministic assistant boundary — 2026-12-04

- Added a separate protocol v1 with 64 KiB frames, bounded prompt/excerpt/approved-memory records, exact nested keys, and no paths, commands, credentials, confirmation state, or arbitrary arguments.
- Added a deterministic fake assistant supporting correlated ordered streaming, allow-listed citations, cancellation, failure, timeout, malformed response, disconnect, and owned shutdown without model, network, database, filesystem, or LocalForge access.
- Added `AssistantService` as the Qt lifecycle and validation boundary. It caps assembled answers, rejects unsupplied citations, and is registered for later QML use without exposing a product surface yet.
- Python assistant protocol suite: 5 passed in 0.12 seconds.
- Focused Qt assistant lifecycle suite: passed in 3.44 seconds.
- Final `./scripts/check.ps1 -Component Ella`: exit 0; build succeeded and 4/4 Qt suites passed in 21.06 seconds.
- Final integration/control/IPC/MCP regression: 169 passed in 28.47 seconds.

## Core Assistant persistence foundation — 2026-12-04

- ADR 0002 fixes the assistant trust boundary: Qt owns retrieval, persistence, memory approval, and execution handoff; model-facing processes receive bounded data and no ambient authority.
- Library schema version 3 adds conversations, ordered messages, validated citation records, reviewable memory suggestions, approved memories, execution drafts, and safe activity records with constrained states and cascade behavior.
- Full backups retain the authoritative database, knowledge exports add a structured `assistant.json`, and restore rejects databases newer than schema version 3.
- Real execution remains opt-in preview. An assistant execution draft can never carry confirmation or directly submit `run`/`resume`.
- Focused workspace/schema/backup suite: passed in 0.35 seconds.
- Final `./scripts/check.ps1 -Component Ella`: exit 0; build succeeded and 3/3 Qt tests passed in 17.47 seconds.

## Bounded idle authorization watch — 2026-11-19

- A runnable real-project snapshot starts a two-second idle watcher over the existing authenticated, bounded `prepare` request; at most one status request can be in flight.
- Identical watcher responses remain silent. Any version, lifecycle state, or run-eligibility change clears the snapshot, which also unchecks the QML authorization control.
- Watch failure, timeout, bridge disconnect, endpoint restart, project/configuration change, mode change, or run submission also clears the snapshot. The bridge's independent submission-time version fence remains mandatory.
- The real-boundary fixture now waits through the owned-conductor endpoint restart, mutates the temporary project, verifies the watcher clears authorization while the bridge remains available, and verifies a run cannot be submitted from the invalidated snapshot.
- The real-mode fixtures now own isolated temporary `QSettings` roots and can run independently of test order.
- Focused execution-service suite after the unchanged-watch-cycle assertion: 12/12 passed in 14.60 seconds.
- Final `./scripts/check.ps1 -Component Ella`: exit 0; build succeeded and 3/3 Qt tests passed in 17.66 seconds.
- Final integration/control/IPC/MCP regression: 164 passed in 28.35 seconds.

No inference, paid call, VM operation, sandbox execution, generated code, benchmark controller, run/resume request, or non-temporary project mutation occurred. M11/release acceptance remains open.

## Real adapter — 2026-11-15

- `localforge.integration.real_engine` maps the existing contract to authenticated conductor `status`, `run`/`resume`, and `cancel` operations for one preconfigured project.
- The bridge never accepts repository paths, project IDs, commands, plans, or arbitrary arguments from UI messages. It never initializes projects or starts a conductor.
- Qt real mode requires `ELLA_LOCALFORGE_STATE_ROOT` and a UUIDv4 `ELLA_LOCALFORGE_PROJECT_ID`; missing configuration fails closed. A per-run confirmation is required in the panel.
- `engine/.venv/Scripts/python.exe -m pytest -q engine/tests/integration`: 12 passed in 0.39 seconds. Tests use injected typed responses and issue no real conductor/model work.
- `ctest --test-dir build-dev --output-on-failure -R ella_execution_service_tests`: passed in 3.68 seconds, including fail-closed real-mode configuration.
- `./scripts/check.ps1 -Component Ella`: exit 0; build succeeded and 3/3 Qt tests passed in 6.93 seconds.
- Integration plus existing IPC/MCP regression (`engine/tests/integration`, `engine/tests/m10/test_ipc.py`, `engine/tests/m11/test_mcp.py`): 128 passed in 0.94 seconds.

No inference, paid call, VM operation, generated-code execution, benchmark controller, or real project mutation was performed. M11/release acceptance remains open.

## Version-bound run confirmation — 2026-11-19

- Added correlated `prepare`/`project_snapshot` messages carrying the selected project UUID, runnable state, durable version, and bounded task counts.
- The Execution lab displays the authenticated identity/version and enables its explicit authorization checkbox only for `ready` or `paused` snapshots.
- `start` now carries `expected_project_version`. The bridge re-reads durable status before mutation and returns `stale_confirmation` without submitting `run`/`resume` if the version changed.
- Snapshot state is cleared on refresh replacement, reconnect, project selection, timeout, failure, and run submission, which also unchecks the QML confirmation.
- `engine/.venv/Scripts/python.exe -m pytest -q engine/tests/integration`: exit 0; 15 passed in 0.29 seconds.
- `./scripts/check.ps1 -Component Ella`: exit 0; build succeeded and 3/3 Qt tests passed in 9.04 seconds.
- Broader integration/control/IPC/MCP regression: 164 passed in 30.61 seconds.
- Final focused desktop execution-service test after real-mode wording review: passed in 5.91 seconds.

No real run/resume request, inference, paid call, VM operation, generated-code execution, benchmark controller, or project mutation was performed. M11/release acceptance remains open.

## Model-free real boundary fixture — 2026-11-19

- Added a test-only seeder that creates a temporary Git repository and `ready` LocalForge project using typed `init` and supplied-plan operations. It performs no inference or run/resume.
- The Qt test launches the real conductor and `localforge.integration.real_engine`, obtains a version-bound snapshot through the authenticated current-user named pipe, then cancels only the temporary fixture project to advance its durable version.
- Submitting the retained confirmation returns `stale_confirmation`; the test verifies no `run` or `resume` is submitted.
- The fixture owns and stops its conductor, and all repository/state/assets/settings data live under temporary directories.
- `ctest --test-dir build-dev --output-on-failure -R ella_execution_service_tests`: exit 0; passed in 9.47 seconds. The CTest capture environment required a 30-second bounded seed-process deadline; observed successful runtime was under 10 seconds.
- Final `./scripts/check.ps1 -Component Ella`: exit 0; build succeeded and 3/3 Qt tests passed in 12.77 seconds.
- Final integration/control/IPC/MCP regression: 164 passed in 30.76 seconds.

No inference, paid call, VM operation, sandbox execution, generated code, benchmark controller, or non-temporary project mutation occurred. M11/release acceptance remains open.

## In-product engine configuration — 2026-11-15

- Settings now validates and persists existing absolute state/assets folders, a UUIDv4 project ID, and an optional existing TOML file bounded to 1 MiB.
- Conductor lifecycle uses a fixed `python -I -m localforge.conductor.server` argument vector. ELLA can stop only the `QProcess` instance it owns and never enumerates or terminates external conductors.
- Simulation remains the default; missing/invalid configuration fails closed. Project initialization, planning, repository selection, and arbitrary commands remain unavailable.
- The desktop lifecycle suite starts and stops an idle conductor in temporary roots without submitting a project operation, model request, VM operation, or generated code.
- Focused execution-service suite: passed in 5.39 seconds after configuration and owned-process coverage was added.
- Final `./scripts/check.ps1 -Component Ella`: exit 0; build succeeded and 3/3 Qt tests passed in 8.51 seconds.
- `engine/.venv/Scripts/python.exe -m pytest -q engine/tests/integration`: exit 0; 12 passed in 0.24 seconds.

## Authenticated project discovery — 2026-11-19

- Added read-only conductor command `projects`. It accepts no project ID, version, or arguments and returns at most 100 summaries containing only ID, status, version, profile, and update time plus a bounded `has_more` flag.
- The real bridge supports catalog mode without a selected project. ELLA can configure/start a conductor, discover projects, and persist only a UUID returned by the latest authenticated catalog response.
- The desktop never opens the engine SQLite database. Objectives, repository paths, plans, events, attempts, model content, and artifacts are excluded from discovery.
- `engine/.venv/Scripts/python.exe -m pytest -q engine/tests/m10/test_control.py engine/tests/integration`: exit 0; 46 passed in 31.70 seconds.
- Broader integration/control/IPC/MCP regression: 162 passed in 31.15 seconds.
- `./scripts/check.ps1 -Component Ella`: exit 0; build succeeded and 3/3 Qt tests passed in 9.36 seconds. The lifecycle test covered an empty authenticated catalog through an idle owned conductor and rejected selection of an undiscovered UUID.
- Post-review catalog correlation/timeout hardening: focused desktop lifecycle test passed in 5.76 seconds.

No inference, paid call, VM operation, generated-code execution, benchmark controller, or real project mutation was performed. M11/release acceptance remains open.

## 2026-12-06 JARVIS turn persistence

- Normalize null partial assistant content before terminal persistence.
- Added regression coverage for failed and interrupted turns before response text, repository reopening, and repeated termination rejection.
- Desktop check passed with the installed Qt toolchain: build succeeded, 6/6 CTest suites passed in 22.65 seconds.
- Remaining JARVIS work packages are pending, beginning with request deadlines.

## 2026-12-06 Assistant deadlines

- Added separate handshake, first-response, stream-idle, overall, and cancellation deadlines. Expiry kills the stalled engine and late inactive responses are ignored.
- Defaults: 15 seconds handshake, 120 seconds first response, 45 seconds idle, 300 seconds overall, 5 seconds cancellation. Simulation retains its 1.8-second first-response deadline.
- Desktop build succeeded. Initial service timeout test exposed the simulation compatibility requirement. After correction and rebuild, all 3 Assistant suites passed in 4.71 seconds. Other 3 desktop suites passed in the preceding run.
- Deadline configuration UI and dedicated real-provider deadline tests remain pending.

## 2026-12-13 Hybrid delegation and timeout recovery

- Built an offline planner, local worker and review loop with one correction, cancellation and citation validation. Live ChatGPT planner integration is pending permission. The signed-in catalog advertised gpt-6.3-astra. No live inference was run.
- Added configurable deadlines and automatic engine recovery after a first-response or mid-answer stall. Both recovery tests successfully submitted a new prompt.
- Desktop build succeeded and 6/6 CTest suites passed in 27.50 seconds. Engine integration tests passed 36/36, including nine hybrid cases. A usable local Qwen runtime has yet to be located or provisioned.

## 2026-12-13 Signed-in Astra and managed Qwen

- Installed and verified llama.cpp b13171 Vulkan and Qwen3.5-9B-Q4_K_M under the ignored tools/local-ai directory. scripts/setup-local-qwen.ps1 -VerifyOnly passed. Deployed Qt runtime dependencies beside build-dev/appSecondBrain.exe.
- Enabled Hybrid in the Windows ELLA profile with the user's permission. The planner receives questions and the reviewer receives questions and drafts. Direct excerpts and memory records stay with the local worker. Drafts can contain derived private information. Local-only mode is available in Settings.
- Live Qt tests used an isolated fictional Atlas meeting. The worker returned Tuesday with a validated source in both modes. An earlier CPU answer omitted its citation, so generation now requires supplied citation IDs for grounded turns.
- With 24 of 33 layers on the RTX 5060, local-only took 10.625 seconds and Hybrid took 26.684 seconds including process startup. The Hybrid test verifies all three progress stages. CPU tests took 10.705 and 23.373 seconds. These are single synthetic runs. All 33 layers also loaded in a separate local check.
- Full check passed with 6 desktop suites and 1295 engine tests passing, 8 skipped for environment prerequisites. After the final citation adjustment, 44 engine integration cases passed. All 6 desktop suites passed again with GPU selection enabled.
- This build supports grounded Assistant questions on the development PC. A standalone installer with the engine and model, general tool gateway, personal connectors, voice and routines remain separate work.

## 2026-12-13 Botanical Dusk desktop redesign

- Added a new Home screen with a time-based greeting, animated botanical artwork, command search, an Assistant composer and recently opened sources. The composer routes through the existing Assistant coordinator. The orb respects reduced motion.
- Added the Botanical Dusk palette and shared fonts, refreshed navigation and page headings, and kept the prior library dashboard accessible from Home.
- Built and deployed a separate preview under build-dusk. Verified Windows captures of Home, Assistant, Library, and Settings against an isolated simulation profile. CTest should run away from the deployed Qt libraries.

## Approved Botanical Dusk screen designs

- Updated Home, Assistant, Library, Workspace and Settings around a shared search bar and sidebar. Added a local task board and kept execution approval in the run dialog.

- Animated the Home orb with a slow float, a moving glass reflection and a changing background glow. Motion stops when Home is hidden or Reduce motion is enabled.

## Phase 1 intelligence

- Started desktop/engine baseline verification and documented the conversation and privacy contract.

- Implemented bounded Chat and Library turns, profile preferences, six-turn-pair history, local memory review and privacy-aware Qwen/Astra routing. Started desktop build and focused verification.

- Focused Python integration passed 45 tests. Qt conversation, memory and source tests passed. Fixed library restore's hard-coded schema ceiling after the v4 migration test caught it.

- Live synthetic checks passed for managed Qwen (greeting and cited Atlas answer) and signed-in Astra Hybrid (standalone Chat with confirmed plan, draft and review). The full five-screen preview rendered with a disposable database.

## Master implementation, Phase 0

Reviewed desktop, engine, audit and legacy handoffs at 2eb017a. See [assessment](docs/capability-matrix.md), [roadmap](docs/personal-assistant-roadmap.md), [dashboard](docs/implementation-status.md) and [handoff](docs/SESSION_HANDOFF.md). All live checks remain deferred.

### 1.3 and 1.4 · Assistant failures and profile

AssistantService and the Python assistant boundary now preflight wire and UTF-16 limits, clean up terminal state, interrupt blocked transports and report failure codes. Added profile ownership before restore, transaction-protected index cleanup and neutral, persistent identity fields.

Baseline build-dev passed 6/6. After changes the service, coordinator and repository CTest suites passed. Python assistant fixtures passed 43 cases. Restore and new scheduler tests failed in the first combined run and remain open.

Next, resolve schema preflight and the joined deadline query, then verify project isolation.

### 1.1–1.2 · Backup and sharing

WorkspaceService validates archives before replacing the destination. DatabaseManager migrates a staged copy. Startup cancels failed or legacy unverified restore requests, retaining the original library. Settings offers separate Markdown, document note and annotation exports. Free text can still contain sensitive material.

Isolated WorkspaceTests passed 19 cases in 2.92 s. Covered two restarts, interruption, changed payloads, future schemas, both size limits and archive scans. Re-select an old archive to restage it.

Next, confirm combined CTest results and complete workspace UI integration.

### 5 and 9 · Workspace persistence

SQLite v5 stores scoped chats, linked files, personal tasks, decision logs, local routines and notices. A one-time transactional import preserves the INI board. Reject cyclic dependencies and invalid state transitions. Timers run only with ELLA open and coalesce missed dates.

Combined build-dev Debug and 7/7 CTest suites passed in 35.39 s, including restart, reminders, recurrence, cancellation, project isolation and the corrected backup preflight. UI wiring is pending.

Next, connect the board, chat picker and dashboard to the new services.

### 6 and 7 · Execution and routing

Added optional v1 inspection, plan, pause and observation for existing authenticated projects. Version and objective checks fence authorization. Reports expose verification, budgets and recovery. Engineering adapters analyze pasted text only. Python routing filters private context before history trimming, reserves model capacity and handles absent CLI locally.

Qt execution suite passed 14 cases. Python passed 27 bridge and receipt cases and 57 assistant fixtures. No native or vendor tool invocation was tested. Only existing Python execution profiles are runnable.

Next, verify the QML controls and run the combined engine regression.

### 2–4 · Conversation, memory and sources

Local chat search, archive, rename, summaries, project-specific resume and partial checkpoints accompany the new response renderer and review actions. Memories support categories, exact duplicates, rule-based conflicts, expiration and trace IDs. Selected Library answers sample up to three project-visible documents. Added XLSX, HTML, code and FPGA report extraction.

Qt coordinator passed project switching, scope, expiry, rendering, chat and citation fixtures. Standalone MemoryBrowser passed 26 tests. The first offscreen render exposed a review dialog binding loop and two literal icon codes. Corrections await the integrated render.

Next, exercise adaptive excerpt budgeting, stale evidence and the complete offscreen matrix.

### 8 · Local productivity and external review

ProductivityService previews selected-folder operations and supports one undo journal per folder. Editable documents are new text revisions. IntegrationService accepts protected credentials and one-use read or search approvals for six destinations. Communications remain drafts.

Isolated Qt suites passed 12 productivity cases and 10 integration cases. Simulated transports only. Office formatting, embedded content and formulas are not preserved in text revisions.

Next, verify both dialogs in the integrated application.

### 10–11 · Desktop integration and first regression

Integrated workspace board, selected documents, conversation tools, file tools, connections and Home shortcuts. Added offscreen subprocess tests with synthetic SQLite data and a second-instance lock check.

First integrated pass completed 10/10 desktop suites in 62.63 s. Full engine pytest passed 1,325 with eight skips in 614.70 s (three pinned Ruff cases, four missing fixed .NET guest runner cases and one Windows symlink privilege case). Standalone synthetic search on 25,000 documents and 250,000 passages found all 100 targets in the first five with 24 ms warm p95.

Next, include migration tests, new scheduling clock, expanded smoke matrix and the reviewed task import before finalizing.

### 5–6 and 9 · Reviewed plans and LocalForge import

Reviewed steps create up to twenty linked tasks atomically. A workspace task in an unlinked project can propose an exact objective to the conductor, with a separate confirmation for the draft and Git ref. The helper checks path identity, repository HEAD, operation id and the resulting draft. Planning and starting still require separate decisions. Local routines use wall-clock time and preserve an upcoming slot on the day of catch-up.

Migration, PersonalWorkspace and Coordinator passed the targeted run. New bridge fixtures passed 62 Python cases and 15 Qt execution cases. Fixtures reproduced a redundant reconnect during review, now guarded. Changed input, moved HEAD and missing consent produced no ref in disposable Git repositories.

Next, verify source follow-ups, scoped discovery and the combined desktop build.

### 2–4 and 10 · Citation recovery and search

The coordinator now resolves follow-ups against the previous answer’s exact cited excerpt hashes. Removed, changed or out-of-scope text requires reselection. The attachment picker searches the entire active scope before limiting results, and Home filters previously opened sources by scope. Ambiguous requests get clarification and execution requests prefill a reviewable task.

Integrated Debug build and all 11 CTest suites passed in 78.66 s, including 14 offscreen surfaces. Added fixtures for changed and unlinked citations and for discovering a source outside the first 200. The separate Office run passed 28 browser cases and 14 productivity cases.

Next, verify report saving and artifact recording across the final build.

### 5, 8 and 9 · Reports and local routines

Project, routine and engineering reports open in File tools. A successful save can be explicitly recorded as a project artifact. The eight routine types now have offline coverage including read state, deadlines, high priority work and project separation. CTest clears the live provider opt-in.

Debug build and all 11 desktop suites passed in 79.06 s. The file creation signal was checked across all seven formats, before and after apply and undo. The suite includes the new slide ordering and malformed Office cases.

Next, finish the direct memory form, full engine rerun and handoff.

### 3 and 11 · Final offline verification

Added a project-bound, explicitly authorized memory form with user provenance, independent of chat and suggestion review. The Windows development build, offline report and eight-scenario validation plan are available. Normal settings and real accounts were left untouched.

Final Debug CTest passed 11/11 in 79.53 s. All 14 isolated screens rendered again without Qt on PATH. The only opt-in live Qt case stayed disabled. LocalForge passed 1,339 tests with 8 environmental skips in 601.83 s. CLI and MCP help succeeded. Standalone SQLite search found all 100 exact targets in the top five with warm p95 of 22 ms. No live validation ran.

Next, hold at the Phase 12 authorization boundary. Review docs/implementation-report.md and docs/final-validation-plan.md before any live activity.

### Owner acceptance of Phases 0–11

The owner accepted the implementation and offline verification as complete within the documented scope. Capability extensions are future work. Phase 12 is the only remaining phase and awaits separate authorization. This decision changes documentation only. The existing offline results and environmental skips still apply.

### 2026-12-20 · Phase 12 scenario 1 with local Qwen

The owner authorized personal-assistant validation only. The opt-in Qt driver ran two fresh profiles with managed Qwen3.5-9B-Q4_K_M and two process restarts each. All 29 turns completed locally. The expanded run passed 40/43 checks. Continuity and memory passed. Revised arithmetic, showing intermediate steps and an edit to reminder text failed. No product changes or further scenarios. Pause for owner review. See [live report](docs/phase-12-local-qwen.md).

### 2026-12-20 · Scenario 1 corrections verified

Separated chat and citation instructions, added bounded user-input subtraction and intermediate steps, and clarified draft editing. A first retry exposed a stale memory-dependent answer and invalid numeric response. Filtered superseded context without changing stored transcripts and required nonempty managed output. Rebuilt the app. Desktop CTest passed 11/11, focused Python checks passed 73/73. Two fresh live local Qwen runs passed the original 43/43 checks each. [Results and limits](docs/phase-12-local-qwen.md). Stop before Scenario 2.

## 2026-12-20 · Phase 12 remaining scenarios

The owner authorized Scenarios 2–8. See [results and evidence](docs/phase-12-scenarios-2-8.md). Added six opt-in test sources. The application and production engine stayed on the Scenario 1 retest build. Research and fictional freelancing passed. The planner passed 29/29 checks, but Qwen misstated progress without the task register. FPGA metric labels required review. A copied feature passed 7/7 independent tests. Stock LocalForge execution remained blocked. Recovery preserved the partial answer and original records, but left worker readiness, observer status and restore residue defects. No accounts, sending, VM creation or production changes.
