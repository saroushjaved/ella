# ELLA implementation and offline verification

20 December 2026 · Windows x64 development build · base `2eb017a` on `codex/ella-unified-workspace`

**The owner accepted Phases 0–11 as complete.** The documented limits define the scope of this build. Extensions are tracked as [future enhancements](personal-assistant-roadmap.md#future-enhancements). This is a local development snapshot with uncommitted source changes. **This report covers the offline milestone.** See [Phase 12 local Qwen results](phase-12-local-qwen.md) for the subsequent authorized run. During Phases 0–11, no live model, paid request, signed-in account test, real agent run, controller, VM provisioning, project mutation by an agent or production workflow was used. The website and installer were excluded.

## What changed

| Phase | Delivered in the application | How to use or inspect it |
|---|---|---|
| 0 | Source and audit inventory, baseline and acceptance criteria | [Roadmap](personal-assistant-roadmap.md), [matrix](capability-matrix.md), [dashboard](implementation-status.md) and [handoff](SESSION_HANDOFF.md) |
| 1 | Profile ownership, transactional v4 to v5 migration, verified private backup, staged restore and recovery, selected exports, assistant wire limits and cancellation | Settings, backup and sharing. Check the contents warning. Restart to apply a staged restore. An invalid request leaves the old library available. |
| 2 | Persistent conversations, resume by workspace, search, rename, archive, excerpts of earlier turns, intent suggestions, formatted responses, edit, regenerate, copy, export, interruption and preferences | Home or Assistant. Use Ctrl+Shift+A to begin a conversation. Open the answer details for context, route and budget information. |
| 3 | Direct user-authored memory, suggestions with separate approval, active-scope ranking, provenance, duplicate and conflict checks, editing, expiry and soft deletion | Assistant → Memory. Review suggestions before use. A direct save authorizes just the entered record. |
| 4 | Indexed PDF, DOCX, XLSX, PPTX, HTML, CSV, JSON, text, Markdown, code and engineering logs. Passage and keyword retrieval, optional semantic search, selected-document questions and navigable citations | Import or drop sources for review. Link documents in Workspace. Attach up to three indexed sources in Assistant. A citation follow-up rechecks the saved text against the active scope. |
| 5 | Projects, directory association, objectives, decisions, milestones, artifacts, progress summaries, workspace switching, archive, chat and task continuity | Workspace → New project or Overview. Associating a directory does not automatically send or index its contents. Select library links explicitly. |
| 6 | Reviewed task import, authenticated project inspection, operation approval, plan, checks, dependencies, pause, cancellation, resume, receipt monitoring, publication evidence and recovery. Local review of code and engineering reports | Workspace → task menu or Run controls. See the approval sequence below. The engineering review accepts pasted text and cannot execute it. |
| 7 | Context and output budgeting, complexity rules, local routing for private context, explicit provider selection, fallback where permitted, terminal errors and process recovery | Settings → AI & Models and Assistant preferences. Keep live providers off during offline checks. |
| 8 | Folder-scoped discovery, duplicate detection, rename, organize, save, conversion, previews and recovery. Drafts, read-only connector adapters and simulated transports | File tools or Connections. Use a new filename for a revision. Save a project report or answer through the same preview. Optionally record a created path in the project. |
| 9 | Task board and list, subtasks, priority, deadlines, prerequisites, criteria, recurrence, reviewed ordered plans, history, notices, eight routines and missed-slot recovery | Workspace → Reminders or Routines. Choose the local time, interval and run limit. Review and dismiss the persisted results. |
| 10 | Botanical Dusk Home, active task and approval counts, conversation and source navigation, command palette, dialogs, reduced motion and appearance | Ctrl+K opens commands, Ctrl+Shift+W opens Workspace, Ctrl+F searches the library, Ctrl+O adds sources. |
| 11 | CTest, isolated Qt screenshots, Python regressions, schema rollback, deterministic conductor fixtures and synthetic search measurements | See the evidence below. The tests use local fixtures and explicit opt-outs for live validation. |

## Approval and persistence boundaries

- The desktop remains the owner of conversations, memory, source selection and permissions. Assistant classification and generated text have no tool authority. A local workflow preview creates at most twenty ordered tasks after review.
- A clean existing local Git checkout can be linked to an existing conductor through a reviewed workspace task. The proposed objective includes completion criteria. The helper checks repository identity and HEAD before confirmation and again before init. Confirmation creates one project draft and an integration ref. The supervisor remains off. Select the resulting UUID in Settings. Planning and running require separate fresh reviews. An uncertain post-confirmation outcome requires reconciliation using the task history UUID before any repeat.
- The ordinary execution endpoint stays bound to one authenticated selection. A supplied objective must match its digest. The engine retains durable receipts, budgets, worktrees, checks and bounded repair. Only published changes correlated to engine evidence count as integrated. Read-only diagnostics or an assistant answer cannot attest to a successful build.
- SQLite stores chat, provenance, project links, task events, routines and notices. Existing records move into Personal. The previous task board is imported once. The Library browser remains a shared catalog, while assistant input is scoped. Moving a document does not erase historical answers. Deleting a memory does not redact earlier conversation text.
- The private ZIP is unencrypted. It contains the database, including private or deleted records and indexed text, plus managed notes. Keep it private. Individual entries are limited to 512 MiB and the expanded payload to 1 GiB. Back up original sources, worktrees, engine state and profile settings separately. Shareable exports contain only chosen active notes, document notes and annotations. Review free text before sharing.

## Windows setup and reproducibility

Use `D:\003-Work\002-Ella\ella_v1`. The application is `build-dev\appSecondBrain.exe`. Keep it with its Qt runtime files and the checkout's `engine\.venv`. This is a Debug build, using Qt 6.11.1, Qt private headers, MinGW 13.1, CMake and Python 3.12.12. The scale fixture was enabled. Optional media, developer sync and native semantic helper builds were disabled.

The prepared engine environment imports `engine/src/localforge`. On another prepared machine, restore the locked dependencies from the local uv cache using `uv sync --locked --dev --offline` inside `engine`. A cache miss requires preparing the missing dependencies before offline checks. No model download or account is needed for these tests.

From the repository root in PowerShell, the following commands reproduce the build and isolated verification. Run the lines individually and check each exit status.

```powershell
$env:PATH = "C:\Qt\6.11.1\mingw_64\bin;C:\Qt\Tools\mingw1310_64\bin;C:\Qt\Tools\CMake_64\bin;" + $env:PATH
$env:ELLA_LIVE_MANAGED_TEST = ""
$env:QT_QPA_PLATFORM = "offscreen"
cmake -S . -B build-dev -G "MinGW Makefiles" -DCMAKE_BUILD_TYPE=Debug -DBUILD_TESTING=ON -DELLA_BUILD_SCALE_BENCHMARKS=ON
cmake --build build-dev -j 4
ctest --test-dir build-dev --output-on-failure
& .\engine\.venv\Scripts\python.exe tests\offline_desktop.py build-dev\appSecondBrain.exe --output build-dev\smoke
Push-Location engine
& .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs
Pop-Location
```

The screenshot command launches the compiled program with temporary settings, synthetic data and simulated services. It removes its disposable profile. Running the executable directly uses normal settings, which can include saved provider or engine configuration. Leave that launch for the authorized validation session. See [Windows development setup](developer-setup-windows.md) for the SDK and deployment steps.

## Limits and remaining risks

1. **Inference and quality.** All answers observed here were fixtures. Confidence is rule-based. Summaries are extracts, memory conflicts are heuristic, math uses a limited set of inline symbols, and chunks arrive after answer validation. The UI shows the current version of referenced memories. Unsent composer drafts survive navigation in the same session. Long history, evidence and selected documents are sampled to fit the context budget.
2. **Search.** No live embedding weights or native semantic helper were exercised. Optional semantic search needs its configured provider and a rebuilt index when content changes. Legacy binary Office formats, recalculating formulas, and exhaustive whole-document analysis are outside the verified extraction path. An omitted passage can change a conclusion.
3. **Engineering.** The import path uses the existing Python CLI execution profile, local fixed drives and standard Git metadata. It rejects linked-worktree metadata files and remote paths. Native C/C++, Qt/QML, CMake, MATLAB, HDL, Vivado and Vitis adapters provide read-only identification and report analysis. There is no automated native toolchain, FPGA build, general package installation or arbitrary shell feature. The previous M11 release qualification remains open.
4. **Documents.** Output formats are TXT, Markdown, CSV, DOCX, XLSX, PPTX and PDF. Revisions are new text-based copies. Original styles, embedded images, macros, formulas and complex workbook or slide layouts are not preserved. Scans cover up to 500 direct files, with a 64 MiB file limit and 100 operations per batch. One undo journal per folder records the latest change set. A saved artifact reference does not copy the file or follow later moves.
5. **Accounts.** Connector access uses manually supplied Windows-protected tokens. There is no automatic OAuth refresh. Gmail lists IDs with separately reviewed snippet access. Calendar lists upcoming events. Drive lists files, GitHub searches issues and pull requests, Notion searches titles and browser research opens an approved search. Results, permissions and token expiry need real-account testing. Communication assistance uses local English drafts and extracts. No send or publish API is exposed. Protected connector data and drafts are separate from the library backup.
6. **Scheduling.** The minute timer runs while ELLA is open. On restart, a missed interval produces one local report. Each project has one schedule per routine type and at most 365 runs per authorization. Research monitoring lists local sources. No background Windows service or scheduled external action exists. Tasks support one direct prerequisite and a subtask hierarchy.
7. **Validation.** Offscreen tests check loading, rendering, logs and the single-instance lock. They do not establish interactive accessibility, long-session behavior, model quality, throughput on actual projects or successful live integration. The Windows SDK warns that the private Qt ZIP API requires matching Qt binaries. Release packaging and the website audit items remain outside this work.

## Final evidence

| Check | Observed result on this machine |
|---|---|
| Baseline | The six original CTest suites passed in 29.27 s. |
| Native build | The Debug application and all test targets linked. The Windows executable is 74,648,181 bytes. SHA-256 `4B2C4AFBDDB57F903F3754BAF3B0C036D83D25B36DC4B9E973AFEBC15FDBB46E`. |
| Desktop regression | **11/11 suites passed in 79.53 s**. MemoryBrowser, Workspace, PersonalWorkspace, Integration, Productivity, Migration, offline UI, ExecutionService, AssistantService, AssistantRepository and AssistantCoordinator. The dedicated managed live inference case was intentionally skipped. |
| UI | The application rendered Home, Assistant, Workspace, Projects, Routines, Connections, Files, Memory, Library, Settings, Tasks, Chats, Sources and Runs at 1440 × 900. A duplicate profile launch was refused. A second pass cleared Qt from PATH and opened all 14 screens with the local runtime. |
| Engine regression | **1,339 passed, 8 skipped, 0 failed in 601.83 s** after the draft import changes. The earlier first pass had 1,325 passes. Isolated import resolved to this checkout. CLI and MCP help returned successfully. |
| Environmental skips | Three pinned Ruff fixture checks lacked the prepared executable. Four guest-runner hash cases lacked the fixed .NET binary. Windows denied symlink creation in one repository test. These checks remain unverified. |
| Retrieval | The standalone desktop SQLite fixture indexed 25,000 synthetic documents with 250,000 passages. 100/100 exact targets appeared in the first five results. The 95th percentile was 22 ms on the final warm pass and 24 ms on the earlier pass. This measures keyword lookup only. |
| Document interoperability | Independent readers opened the synthetic DOCX, XLSX, PPTX and PDF outputs. Qt fixtures covered revisions, cancellation, duplicate paths, rollback and recovery. |
| Safety and recovery | Disposable databases exercised migration, rollback, restore interruption, repeat startup, expiring and unlinked context, cancellation and service restart. Disposable Git and authenticated test pipes exercised stale approvals, rejection, changed input and commit, draft creation and recovery without invoking a live worker. |

The desktop and engine tests required normal local Windows permissions for temporary directories, pipes and credential protection outside the restricted shell. No network dependency was needed for the final runs. Local evidence is in `build-dev/release-check.log`, `build-dev/release-check.tests`, `build-dev/standalone-smoke.log`, `build-dev/smoke/`, `build-dev/engine-final.log` and `build-dev/search-final.json`. Build outputs are intentionally ignored by Git.

The original audit's application findings 1, 2, 4, 5 and 8 have code fixes and offline evidence. Website findings 3, 6 and 7 are deferred. During integration, the fixtures caught a staged-schema mismatch, an ambiguous reminder query, a dialog binding loop, a stale endpoint startup timer and malformed Office extraction. Fixes passed the final regression. No failing test remains in the executed set. The environmental skips, capability boundaries above and live scenarios remain open.

## Validation sequence

Only the initial local Qwen personal-assistant check has been authorized so far. Start with a separate profile, reviewed data, a recoverable backup and an agreed provider budget. Proceed through personal continuity, cited research, a copied software project, FPGA report review, freelancing drafts, personal planning, an approved multi-step task, then deliberate recovery failures. Record the proof at each step in the [validation plan](final-validation-plan.md). A failure to preserve privacy, scope, data, cancellation or verified status stops the affected scenario. Provider consent, account authorization, spending and permission to publish or send are separate decisions.
