# Personal assistant roadmap

[Master directive](../MASTER_IMPLEMENTATION.md) · [Dashboard](implementation-status.md) · [Handoff](SESSION_HANDOFF.md)

Milestones may overlap where they have independent tests. Preserve the Qt process boundary, legacy CLI/MCP, private profiles and one-time approval semantics. Run isolated regressions before accepting a milestone.

| Phase | Milestones and offline acceptance |
|---|---|
| 0 | Inventory source and handoffs. Identify existing boundaries, gaps, tests and test environments. |
| 1 | Restore notes through two starts and injected failures. Audit every export entry. Reject oversized frames without losing the next turn. Verify identity reset, restart and single profile ownership. |
| 2 | Find, resume, rename and archive conversations. Bound history and resolve references. Exercise intent ambiguity and denial of implicit execution. Render, reuse and export answers. Round-trip preferences. |
| 3 | Approve, reject, expire, compare and delete typed memories. Inspect context origins. Prove project isolation across restart and external routing. |
| 4 | Extract synthetic office, text and engineering sources. Select and compare sources, resolve citations, reindex edits, test hybrid ranking. |
| 5 | Create and import projects, link documents and tasks, report progress, archive and resume without cross-project data. |
| 6 | Inspect a project, authorize against current version, observe lifecycle, recover without replay. Exercise read-only engineering adapters and verification failures. |
| 7 | Verify allowed destinations, budgets and fallback on scripted responses and unavailable providers. |
| 8 | Preview and undo local operations, round-trip generated documents, test permission failures and simulated connector traffic. |
| 9 | Migrate board tasks, enforce dependencies, recur and notify once after missed dates. Audit opt-in local routines and cancellation. |
| 10 | Inspect actual persisted dashboard, switching, keyboard access, attachments, light/dark and empty/error states on isolated profiles. |
| 11 | Build, run CTest, pytest, synthetic performance and offscreen UI checks. Record skips, outstanding work and executable. |
| 12 | All eight scenarios exercised. Review [Scenario 1](phase-12-local-qwen.md) and [Scenarios 2–8](phase-12-scenarios-2-8.md). Remaining work covers worker reconnection, execution history, restore cleanup, numerical grounding and a qualified LocalForge run. |

## Verification checkpoint

The owner accepted Phases 0–11 as complete within the scope of the [implementation report](implementation-report.md). Phase 12 began with the local personal-assistant check only. Pause after reporting the results.

## Future enhancements

The owner accepted the current limits. These are candidate extensions for later work, with no delivery date or priority assigned.

- Add controlled execution and independent verification for native and FPGA toolchains.
- Preserve complex layouts, formulas and embedded media in document revisions.
- Extend connector authentication and permission controls beyond manual tokens and read-only operations.
- Support scheduled local work while the desktop is closed.
- Extend semantic retrieval, context handling, response streaming and formatting beyond the current implementation.

## Milestone log

- Phase 0 source assessment complete at 2eb017a. See the capability matrix.
- **1.3 and 1.4 · Assistant failures and profile** AssistantService and the Python assistant boundary now preflight wire and UTF-16 limits, clean up terminal state, interrupt blocked transports and report failure codes. Added profile ownership before restore, transaction-protected index cleanup and neutral, persistent identity fields. Next, resolve schema preflight and the joined deadline query, then verify project isolation.
- **1.1–1.2 · Backup and sharing** WorkspaceService validates archives before replacing the destination. DatabaseManager migrates a staged copy. Startup cancels failed or legacy unverified restore requests, retaining the original library. Settings offers separate Markdown, document note and annotation exports. Free text can still contain sensitive material. Next, confirm combined CTest results and complete workspace UI integration.
- **5 and 9 · Workspace persistence** SQLite v5 stores scoped chats, linked files, personal tasks, decision logs, local routines and notices. A one-time transactional import preserves the INI board. Reject cyclic dependencies and invalid state transitions. Timers run only with ELLA open and coalesce missed dates. Next, connect the board, chat picker and dashboard to the new services.
- **6 and 7 · Execution and routing** Added optional v1 inspection, plan, pause and observation for existing authenticated projects. Version and objective checks fence authorization. Reports expose verification, budgets and recovery. Engineering adapters analyze pasted text only. Python routing filters private context before history trimming, reserves model capacity and handles absent CLI locally. Next, verify the QML controls and run the combined engine regression.
- **2–4 · Conversation, memory and sources** Local chat search, archive, rename, summaries, project-specific resume and partial checkpoints accompany the new response renderer and review actions. Memories support categories, exact duplicates, rule-based conflicts, expiration and trace IDs. Selected Library answers sample up to three project-visible documents. Added XLSX, HTML, code and FPGA report extraction. Next, exercise adaptive excerpt budgeting, stale evidence and the complete offscreen matrix.
- **8 · Local productivity and external review** ProductivityService previews selected-folder operations and supports one undo journal per folder. Editable documents are new text revisions. IntegrationService accepts protected credentials and one-use read or search approvals for six destinations. Communications remain drafts. Next, verify both dialogs in the integrated application.
- **10–11 · Desktop integration and first regression** Integrated workspace board, selected documents, conversation tools, file tools, connections and Home shortcuts. Added offscreen subprocess tests with synthetic SQLite data and a second-instance lock check. Next, include migration tests, new scheduling clock, expanded smoke matrix and the reviewed task import before finalizing.
- **5–6 and 9 · Reviewed plans and LocalForge import** Reviewed steps create up to twenty linked tasks atomically. A workspace task in an unlinked project can propose an exact objective to the conductor, with a separate confirmation for the draft and Git ref. The helper checks path identity, repository HEAD, operation id and the resulting draft. Planning and starting still require separate decisions. Local routines use wall-clock time and preserve an upcoming slot on the day of catch-up. Next, verify source follow-ups, scoped discovery and the combined desktop build.
- **2–4 and 10 · Citation recovery and search** The coordinator now resolves follow-ups against the previous answer’s exact cited excerpt hashes. Removed, changed or out-of-scope text requires reselection. The attachment picker searches the entire active scope before limiting results, and Home filters previously opened sources by scope. Ambiguous requests get clarification and execution requests prefill a reviewable task. Next, verify report saving and artifact recording across the final build.
- **5, 8 and 9 · Reports and local routines** Project, routine and engineering reports open in File tools. A successful save can be explicitly recorded as a project artifact. The eight routine types now have offline coverage including read state, deadlines, high priority work and project separation. CTest clears the live provider opt-in. Next, finish the direct memory form, full engine rerun and handoff.
- **3 and 11 · Final offline verification** Added a project-bound, explicitly authorized memory form with user provenance, independent of chat and suggestion review. The Windows development build, offline report and eight-scenario validation plan are available. Normal settings and real accounts were left untouched. Next, hold at the Phase 12 authorization boundary. Review docs/implementation-report.md and docs/final-validation-plan.md before any live activity.

### 2026-12-20 · Phase 12 scenario 1 with local Qwen

The owner authorized personal-assistant validation only. The opt-in Qt driver ran two fresh profiles with managed Qwen3.5-9B-Q4_K_M and two process restarts each. All 29 turns completed locally. The expanded run passed 40/43 checks. Continuity and memory passed. Revised arithmetic, showing intermediate steps and an edit to reminder text failed. No product changes or further scenarios. Pause for owner review. See [live report](phase-12-local-qwen.md).

### 2026-12-20 · Scenario 1 corrections verified

Separated chat and citation instructions, added bounded user-input subtraction and intermediate steps, and clarified draft editing. A first retry exposed a stale memory-dependent answer and invalid numeric response. Filtered superseded context without changing stored transcripts and required nonempty managed output. Rebuilt the app. Desktop CTest passed 11/11, focused Python checks passed 73/73. Two fresh live local Qwen runs passed the original 43/43 checks each. [Results and limits](phase-12-local-qwen.md). Stop before Scenario 2.

### 2026-12-20 · Scenarios 2–8

[Live and scripted evidence](phase-12-scenarios-2-8.md) identifies the next work. Reproduce managed worker readiness after a provider failure, reconcile observer status and recover interrupted file publication safely. Compare model answers with authoritative task and report fields. Repeat live software and multistep execution on a qualified isolated host.
