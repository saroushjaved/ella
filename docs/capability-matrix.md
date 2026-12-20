# ELLA capability matrix

## Accepted coverage for Phases 0–11

The owner accepted these capabilities and their current limits. The [live validation record](phase-12-scenarios-2-8.md) tracks evidence and exceptions. See [future enhancements](personal-assistant-roadmap.md#future-enhancements) for possible extensions.

| Feature | Offline evidence | Unverified or limited scope |
|---|---|---|
| Recovery and privacy | Workspace, migration, profile lock, archive inspection | Unencrypted private archive. Source files and settings need separate preservation. |
| Conversation and personal context | Qt coordinator, repository, service, mock providers | Post-validation chunks, bounded extracts, rule-based classification and conflict detection |
| Retrieval and attachments | Browser fixtures, stale citation checks, synthetic keyword scale | Up to three selected sources. Live semantic weights and research quality pending |
| Workspace and reminders | Import, isolated projects, atomic plans, eight routine kinds, restart and dismissals | Timer operates while open with missed-slot catch-up |
| Execution | Qt bridge, typed requests, current-user pipe, disposable Git, control and verification tests | Python checking profiles. Native engineering adapters review supplied text. M11 qualification is open. |
| Productivity and connectors | Reviewed changes, recovery, seven formats, external mock transports | Text revisions, manual tokens, read-only lookups, unsent drafts |
| Desktop | 11 suites, 14 isolated renders, local DLL startup | Real interaction, accessibility and extended use pending |

See the [full report](implementation-report.md) for specific limits and the [dashboard](implementation-status.md) for verification state.

## Phase 12 · Local Qwen personal-assistant result

The [live check](phase-12-local-qwen.md) confirmed chat persistence, profile settings, approved memory recall, isolation and deletion across processes. After correction the model computed the revised allocation, explained both subtractions and revised the reminder properly on two fresh profiles. The arithmetic helper covers explicit integer subtraction and single-unit time allocations only. See [Scenarios 2–8](phase-12-scenarios-2-8.md) for the follow-up.

## Source assessment at 2eb017a

| Area | Reusable implementation | Deficit or risk | Offline evidence to extend |
|---|---|---|---|
| Profile | DatabaseManager v4, WAL, migration copy and quick_check. WorkspaceService ZIP and staged notes | Mixed Windows path separators, failed startup loop, inconsistent bounds, export includes deleted memories and private history | WorkspaceTests stops after staging |
| Assistant | AssistantCoordinator, AssistantRepository, AssistantService. Atomic message pairs, citation hashes, six recent pairs, deadlines and recovery | Oversized wire results, UTF-16 disagreement, no archive controls, hardcoded identity, plain-text transcript | AssistantService, Repository and Coordinator Qt tests and Python integration |
| Memory | Pending suggestions, explicit user approval, provenance, soft deletion | Global visibility, no expiration, conflict resolution or usage trace | Add two-project fixture |
| Library | LibraryService, IndexingService, ContentExtractor, FTS5 passages, SemanticSearchService optional helper, Reader | XLSX and engineering coverage, selected-document workflows and ranking. Optional native weights may be absent | MemoryBrowser tests, synthetic retrieval measurements |
| Projects and tasks | ExecutionPage Settings JSON and three lanes | No project scope, dependencies, deadlines, durable scheduler or relational backup. Preserve old board on import | Migration and restart fixture |
| Execution | ExecutionService, real_engine, ControlService, Conductor and durable scheduler. Version-bound start/cancel, isolated worktrees, check profiles, bounded repairs, supervisor budgets, CLI and MCP | Desktop run text does not define a plan. Missing inspection, pause, engineering reports and durable review. Prior M46 URL trial reached 6/10, release acceptance remains open | ExecutionService fake scenarios and temporary named-pipe fixture, Python m10/m11 and repository suites |
| AI | Loopback Qwen, opt-in Hybrid planning/review, fixed direct cloud, DPAPI | Consent and context must survive new inputs. History length and response bytes differ. Guard external routing on every turn | Injected transports and strict protocol tests |
| Productivity | SecureStorage, experimental cloud sync, notes and export infrastructure | No general tool authorization, document generation, connector suite or proactive workflow | Disposable files and injected transports |
| UX | Botanical Dusk, Qt Quick pages, screenshot harness | Separate surfaces and sparse local activity, no integrated project picker. Dense one-line repository methods and historical documentation drift complicate maintenance | Isolated offscreen renders and functional tests |

## Implementation changes

- **1.3 and 1.4 · Assistant failures and profile** AssistantService and the Python assistant boundary now preflight wire and UTF-16 limits, clean up terminal state, interrupt blocked transports and report failure codes. Added profile ownership before restore, transaction-protected index cleanup and neutral, persistent identity fields.

- **1.1–1.2 · Backup and sharing** WorkspaceService validates archives before replacing the destination. DatabaseManager migrates a staged copy. Startup cancels failed or legacy unverified restore requests, retaining the original library. Settings offers separate Markdown, document note and annotation exports. Free text can still contain sensitive material.

- **5 and 9 · Workspace persistence** SQLite v5 stores scoped chats, linked files, personal tasks, decision logs, local routines and notices. A one-time transactional import preserves the INI board. Reject cyclic dependencies and invalid state transitions. Timers run only with ELLA open and coalesce missed dates.

- **6 and 7 · Execution and routing** Added optional v1 inspection, plan, pause and observation for existing authenticated projects. Version and objective checks fence authorization. Reports expose verification, budgets and recovery. Engineering adapters analyze pasted text only. Python routing filters private context before history trimming, reserves model capacity and handles absent CLI locally.

- **2–4 · Conversation, memory and sources** Local chat search, archive, rename, summaries, project-specific resume and partial checkpoints accompany the new response renderer and review actions. Memories support categories, exact duplicates, rule-based conflicts, expiration and trace IDs. Selected Library answers sample up to three project-visible documents. Added XLSX, HTML, code and FPGA report extraction.

- **8 · Local productivity and external review** ProductivityService previews selected-folder operations and supports one undo journal per folder. Editable documents are new text revisions. IntegrationService accepts protected credentials and one-use read or search approvals for six destinations. Communications remain drafts.

- **10–11 · Desktop integration and first regression** Integrated workspace board, selected documents, conversation tools, file tools, connections and Home shortcuts. Added offscreen subprocess tests with synthetic SQLite data and a second-instance lock check.

- **5–6 and 9 · Reviewed plans and LocalForge import** Reviewed steps create up to twenty linked tasks atomically. A workspace task in an unlinked project can propose an exact objective to the conductor, with a separate confirmation for the draft and Git ref. The helper checks path identity, repository HEAD, operation id and the resulting draft. Planning and starting still require separate decisions. Local routines use wall-clock time and preserve an upcoming slot on the day of catch-up.

- **2–4 and 10 · Citation recovery and search** The coordinator now resolves follow-ups against the previous answer’s exact cited excerpt hashes. Removed, changed or out-of-scope text requires reselection. The attachment picker searches the entire active scope before limiting results, and Home filters previously opened sources by scope. Ambiguous requests get clarification and execution requests prefill a reviewable task.

- **5, 8 and 9 · Reports and local routines** Project, routine and engineering reports open in File tools. A successful save can be explicitly recorded as a project artifact. The eight routine types now have offline coverage including read state, deadlines, high priority work and project separation. CTest clears the live provider opt-in.

- **3 and 11 · Final offline verification** Added a project-bound, explicitly authorized memory form with user provenance, independent of chat and suggestion review. The Windows development build, offline report and eight-scenario validation plan are available. Normal settings and real accounts were left untouched.
