# MASTER IMPLEMENTATION PROMPT — ELLA Personal AI Assistant

## 1. Primary objective

Develop ELLA into a fully functional, dependable, intelligent personal AI assistant that I can use extensively for my daily professional and personal work.

ELLA should eventually become my primary interface for engineering, software development, FPGA development, research, document management, freelancing, productivity and administrative work.

The immediate objective is personal usability. Public release, commercialization, website development and distribution are deferred.

Complete the implementation first. **All live AI inference, live execution validation and real-world acceptance testing must be performed during the final validation phase.**

## 2. Project context

The canonical repository is:

```text
D:\003-Work\002-Ella\ella_v1
```

The existing architecture consists of:

- C++ and Qt/QML desktop application.
- Python-based LocalForge execution engine.
- Qwen local AI provider.
- Astra intelligence and planning provider.
- Hybrid AI coordination.
- SQLite knowledge and memory storage.
- Document indexing and retrieval.
- Assistant conversation management.
- Task and workspace management.

Read the following before implementation:

```text
AGENTS.md
README.md
CONTEXT.md
progress.md
docs/architecture.md
docs/roadmap.md
engine/implementation.md
engine/progress.md
../ELLA-audit.md
```

Inspect the actual implementation and establish the current capabilities, incomplete features, technical debt and integration gaps.

Preserve existing functional components and build upon them.

## 3. Development rules

- Work autonomously through the implementation phases.
- Maintain compatibility with existing LocalForge interfaces.
- Preserve existing security boundaries and execution safeguards.
- Retain the current visual design language.
- Avoid unnecessary architectural rewrites.
- Implement production-quality functionality.
- Avoid placeholder implementations and simulated functionality in normal product workflows.
- Use simulations, fixtures and mock providers for development testing.
- Maintain persistent application state.
- Ensure long-running operations support cancellation and recovery.
- Keep the application responsive during background operations.
- Preserve user data through database migrations.
- Document important architectural decisions.
- Update progress documentation after every completed milestone.
- Continue through all authorized implementation phases without stopping after each milestone for approval.
- Ask questions only when a genuine decision or external dependency prevents further progress.

Do not modify the website during this implementation project.

## 4. Target architecture

Develop ELLA around the following responsibilities.

```mermaid
flowchart TD
    U[User] --> E[ELLA Desktop]
    E --> O[Assistant Coordinator]
    O --> M[Memory and Personal Context]
    O --> K[Knowledge and Retrieval]
    O --> T[Task and Project Management]
    O --> Q[Qwen Local Intelligence]
    O --> A[Astra Planning and Reasoning]
    O --> L[LocalForge Execution Engine]
    L --> F[Files and Projects]
    L --> D[Development Tools]
    L --> V[Verification and Recovery]
    O --> I[External Tool Integrations]
    V --> O
```

### ELLA

Owns the user experience, conversations, personal context, permissions, memory, knowledge, task management and coordination.

### Qwen

Handles local intelligence, everyday conversations, private document processing, summarization, classification and suitable local reasoning tasks.

### Astra

Handles eligible advanced reasoning, complex planning, technical analysis and review within the configured privacy and authorization policies.

### LocalForge

Handles controlled execution, coding, project modification, tool invocation, verification, recovery and execution history.

Develop seamless coordination between these components while preserving their established boundaries.

---

# PHASE 0 — Architecture assessment and implementation planning

Perform a detailed source-level assessment of the complete desktop application and LocalForge engine.

Establish:

- Existing implemented capabilities.
- Partially implemented capabilities.
- Missing functionality.
- Integration gaps.
- Existing technical debt.
- Data persistence requirements.
- Provider limitations.
- Execution limitations.
- Relevant existing tests.
- Opportunities to reuse existing functionality.

Create and maintain:

```text
docs/personal-assistant-roadmap.md
docs/implementation-status.md
docs/capability-matrix.md
docs/final-validation-plan.md
```

Break the implementation into measurable milestones with acceptance criteria.

Proceed directly into implementation after completing the assessment.

---

# PHASE 1 — Stability, reliability and data integrity

Resolve the relevant findings from the existing audit.

### 1.1 Backup and restoration

- Fix Windows path handling.
- Implement reliable restoration across application restarts.
- Prevent unsuccessful restores from blocking future startup.
- Implement recovery from interrupted restoration.
- Validate backup compatibility before saving.
- Ensure backup and restoration size restrictions are consistent.
- Preserve existing data when restoration fails.

### 1.2 Privacy and exports

- Separate personal backups from shareable exports.
- Exclude deleted memories from ordinary exports.
- Prevent unintended exposure of conversations and personal information.
- Allow users to select export categories.
- Clearly communicate the contents of exported archives.

### 1.3 Assistant reliability

- Resolve oversized protocol frame failures.
- Align Python and Qt message limits.
- Guarantee terminal request cleanup.
- Implement reliable cancellation.
- Improve timeout handling.
- Recover from provider crashes and disconnects.
- Prevent permanently busy assistant states.
- Provide meaningful error messages.

### 1.4 Application reliability

- Improve startup and shutdown behavior.
- Recover interrupted operations.
- Prevent duplicate background processes.
- Improve database transaction handling.
- Implement useful diagnostics.
- Remove hardcoded personal identity values.
- Ensure all settings persist correctly.

**Acceptance criteria:** ELLA builds successfully, passes offline regression tests and safely handles simulated failures and interrupted operations.

---

# PHASE 2 — Personal intelligence and conversational experience

Develop ELLA into a capable conversational assistant.

### 2.1 Conversational continuity

Implement:

- Persistent conversation history.
- Conversation renaming, searching and archiving.
- Context-aware follow-up questions.
- Conversation summarization.
- Long conversation context management.
- Reference resolution.
- Conversation recovery after restart.
- Switching between conversations without losing state.

### 2.2 Intelligent request coordination

ELLA should distinguish between:

- General conversation.
- Knowledge retrieval.
- Document analysis.
- Research.
- Personal memory.
- Task creation.
- Project management.
- Coding.
- File operations.
- Tool execution.
- Multistep workflows.

Implement structured intent classification, confidence handling and clarification where necessary.

A classified intent must never independently grant execution permission.

### 2.3 Response quality

Support:

- Markdown rendering.
- Syntax-highlighted code.
- Tables.
- Mathematical expressions.
- Source citations.
- Expandable technical details.
- Copying and exporting answers.
- Regenerating responses.
- Editing and resubmitting prompts.
- Streaming responses.
- Response interruption.

### 2.4 Personalization

Implement configurable preferences for:

- Name.
- Communication style.
- Technical experience.
- Preferred response length.
- Languages.
- Units.
- Preferred development tools.
- Working directories.
- Professional interests.
- Frequently used workflows.

---

# PHASE 3 — Long-term memory and personal knowledge

Develop a structured, persistent memory system.

### 3.1 Memory categories

Support:

- Personal information.
- Professional background.
- Preferences.
- Skills.
- Projects.
- Clients.
- Commitments.
- Decisions.
- Important facts.
- Recurring workflows.
- Lessons learned.

### 3.2 Memory management

Implement:

- Explicit memory creation.
- Suggested memories requiring approval.
- Memory editing and deletion.
- Memory provenance.
- Duplicate detection.
- Conflicting information detection.
- Memory relevance scoring.
- Memory expiration where appropriate.
- Project-specific memories.
- Memory search.
- Memory review interface.

### 3.3 Context assembly

Construct relevant context for each request using:

- Current conversation.
- Recent relevant conversations.
- Approved memories.
- Active project.
- Relevant documents.
- Current tasks.
- User preferences.

Respect provider context limits, privacy policies and explicit sharing permissions.

Provide visibility into which memories and sources influenced an answer.

**Acceptance criteria:** Offline fixtures demonstrate relevant context selection, persistence, conflict handling, deletion and isolation between unrelated projects.

---

# PHASE 4 — Knowledge library and document intelligence

Extend the existing knowledge library into a comprehensive personal research environment.

### 4.1 Document support

Support indexing and processing of:

- PDF.
- Word.
- Excel.
- PowerPoint.
- Markdown.
- Plain text.
- CSV.
- JSON.
- HTML.
- Source code.
- Technical documentation.
- Engineering reports.
- Research papers.
- Log files.

### 4.2 Knowledge retrieval

Implement or improve:

- Full-text search.
- Semantic retrieval through an interchangeable embedding provider.
- Hybrid search.
- Metadata filtering.
- Document chunking.
- Ranking and reranking.
- Duplicate detection.
- Incremental indexing.
- Watched directories.
- Stale document detection.
- Cross-document retrieval.

### 4.3 Document workflows

ELLA should support requests such as:

- Summarize this document.
- Compare these two reports.
- Extract the requirements.
- Identify contradictions.
- Find previous work relating to this subject.
- Generate a literature review.
- Extract action items.
- Explain a technical specification.
- Create a structured report from selected documents.

Preserve source references and provide navigation back to supporting passages.

---

# PHASE 5 — Project and workspace intelligence

Implement persistent project-based workspaces.

Each project should support:

- Project name and description.
- Working directories.
- Project objectives.
- Associated documents.
- Conversations.
- Project-specific memories.
- Tasks and milestones.
- Dependencies.
- Deadlines.
- Technical decisions.
- Execution history.
- Generated artifacts.
- Progress summaries.

ELLA should understand the active project and maintain continuity between sessions.

Support multiple independent projects without unintentionally mixing their context.

Implement workflows for:

- Creating a project.
- Importing an existing project.
- Selecting an active project.
- Reviewing project status.
- Generating progress reports.
- Identifying incomplete work.
- Resuming previous work.
- Recording decisions.
- Archiving completed projects.

---

# PHASE 6 — Complete LocalForge integration

This is a major implementation priority.

Perform a detailed assessment of LocalForge's existing capabilities before extending them. Reuse its existing orchestration, supervision, verification, budgeting, persistence and recovery mechanisms.

### 6.1 Unified task lifecycle

Implement a complete workflow:

```text
User request
    ↓
Intent identification
    ↓
Context gathering
    ↓
Task specification
    ↓
Planning
    ↓
Permission evaluation
    ↓
Execution
    ↓
Verification
    ↓
Repair if necessary
    ↓
Result presentation
    ↓
Persistent history
```

### 6.2 Execution interface

Provide an integrated execution experience displaying:

- Task objectives.
- Execution plan.
- Current step.
- Completed steps.
- Pending actions.
- Files affected.
- Verification results.
- Errors.
- Recovery attempts.
- Resource consumption.
- Generated artifacts.
- Final results.

Support:

- Pause.
- Resume.
- Cancel.
- Retry.
- Review.
- Approval.
- Recovery following application restart.

### 6.3 Software development capabilities

Support controlled workflows for:

- Repository inspection.
- Codebase understanding.
- Feature implementation.
- Bug fixing.
- Refactoring.
- Build configuration.
- Compilation.
- Test execution.
- Error analysis.
- Documentation.
- Git status and change review.
- Patch generation.
- Dependency management.

### 6.4 Engineering workflows

Design extensible adapters for:

- C and C++.
- Python.
- Qt and QML.
- CMake.
- MATLAB.
- Verilog and SystemVerilog.
- VHDL.
- Vivado.
- Vitis.
- FPGA synthesis and implementation reports.
- Timing reports.
- Resource utilization reports.

Use controlled tool definitions and existing execution boundaries.

### 6.5 Verification and recovery

Ensure LocalForge can:

- Define measurable completion criteria.
- Verify generated results.
- Detect unsuccessful operations.
- Diagnose failures.
- Attempt bounded repairs.
- Preserve previous working states.
- Report unresolved failures honestly.
- Prevent false completion claims.

Never treat generated explanations as proof of successful execution.

---

# PHASE 7 — Hybrid AI coordination

Improve coordination between Qwen, Astra and LocalForge.

### Local intelligence

Use Qwen for suitable tasks involving:

- Everyday conversation.
- Private information.
- Local document processing.
- Classification.
- Summarization.
- Context preparation.
- Routine technical assistance.

### Advanced intelligence

Use Astra for eligible tasks involving:

- Complex reasoning.
- Planning.
- Architecture decisions.
- Technical review.
- Difficult problem solving.
- Reviewing proposed solutions.

### Execution

Use LocalForge for authorized actions involving tools, files and project execution.

### Coordination requirements

Implement:

- Capability-based routing.
- Configurable provider selection.
- Context budgeting.
- Token budgeting.
- Provider availability handling.
- Local fallback where permitted.
- Explicit external processing indicators.
- Provider failure recovery.
- Task complexity estimation.
- Privacy-aware context filtering.
- Structured information exchange.

Maintain existing restrictions on external transmission of personal data, project content, documents, memories and conversation history unless explicitly authorized.

Use deterministic provider fixtures throughout implementation.

---

# PHASE 8 — Daily productivity tools

Implement a modular tool system with explicit capabilities and permissions.

### 8.1 File management

- File discovery.
- Folder organization.
- File creation.
- File renaming.
- Document conversion.
- Duplicate identification.
- Batch operation previews.
- Reversible operations where practical.

### 8.2 Document generation

Support generating and editing:

- Word documents.
- Excel spreadsheets.
- PowerPoint presentations.
- PDF reports.
- Markdown documentation.
- CSV files.
- Technical reports.
- Project proposals.
- Meeting notes.
- Progress reports.

### 8.3 External integrations

Develop configurable integration adapters for:

- Gmail.
- Google Calendar.
- Google Drive.
- GitHub.
- Notion.
- Browser-based research.

Implement authentication interfaces, credential storage, connection status, permission handling and mock transports.

Defer live authentication and external account operations until final validation.

### 8.4 Communication assistance

Support:

- Email drafting.
- Email summarization.
- Client communication preparation.
- Proposal drafting.
- Meeting preparation.
- Follow-up identification.
- Action item extraction.

Require explicit authorization before sending communications or publishing externally.

---

# PHASE 9 — Task management and proactive assistance

Implement a persistent personal task management system.

Support:

- Tasks.
- Subtasks.
- Priorities.
- Deadlines.
- Dependencies.
- Recurring tasks.
- Reminders.
- Project associations.
- Completion criteria.
- Progress tracking.
- Execution history.

Develop configurable workflows for:

- Morning briefings.
- Daily planning.
- Weekly reviews.
- Deadline monitoring.
- Project status summaries.
- Research monitoring.
- Pending commitment tracking.
- End-of-day summaries.

Provide a background scheduler with:

- Persistent scheduling.
- Explicit authorization.
- Execution limits.
- Cancellation.
- Missed schedule handling.
- Notification management.
- Audit history.

Keep scheduled external actions disabled until explicitly enabled by the user.

---

# PHASE 10 — User experience and daily usability

Preserve the existing Botanical Dusk visual identity while refining usability.

Improve:

- Home dashboard.
- Unified assistant input.
- Conversation navigation.
- Project switching.
- File attachments.
- Drag-and-drop support.
- Task visibility.
- Execution monitoring.
- Memory management.
- Search.
- Settings.
- Notifications.
- Keyboard shortcuts.
- Responsive layouts.
- Loading states.
- Error messages.
- Accessibility.
- Light and dark appearance where supported.

The interface should make common actions easy to discover.

A user should be able to begin most workflows from the main assistant input.

### Home dashboard

Include useful information such as:

- Current projects.
- Today's tasks.
- Upcoming deadlines.
- Recent conversations.
- Recent documents.
- Pending approvals.
- Active executions.
- Suggested next actions.

Display real persisted information. Avoid fabricated dashboard content.

---

# PHASE 11 — Offline testing and integration verification

Perform offline engineering verification throughout development and complete a comprehensive regression pass before live validation.

Implement and run:

- Unit tests.
- Integration tests.
- Database migration tests.
- Backup and restoration tests.
- Memory persistence tests.
- Retrieval tests.
- Context isolation tests.
- Mock AI provider tests.
- Protocol compatibility tests.
- LocalForge deterministic execution fixtures.
- Cancellation tests.
- Timeout tests.
- Recovery tests.
- Permission boundary tests.
- UI smoke tests.
- Simulated external integration tests.
- Offline performance measurements.

Use temporary profiles, synthetic documents, disposable repositories and deterministic fixtures.

Build the complete application and resolve regressions.

Maintain a clear distinction between:

- Implemented.
- Build verified.
- Offline tested.
- Live validation pending.
- Live validated.
- Blocked.

Do not claim live readiness from offline test results.

---

# PHASE 12 — Final live validation

**This phase must remain deferred until all preceding implementation phases are complete.**

Before starting any live validation, produce a comprehensive readiness report and request my authorization.

Until that authorization is provided, do not perform:

- Live Qwen inference.
- Live Astra inference.
- Paid API calls.
- Real external provider requests.
- Live LocalForge agent runs.
- Benchmark controller execution.
- VM provisioning.
- Real project modification through LocalForge.
- External account authentication.
- Email sending.
- Production operations.
- Real-world scheduled automations.

The final validation plan should include the following scenarios.

### Scenario 1 — Personal assistant

Conduct natural conversations, verify continuity, personalization and memory across restarts.

### Scenario 2 — Research assistant

Analyze actual technical documents, compare sources and generate a cited research summary.

### Scenario 3 — Software engineering

Provide an existing development project copy, request a feature, implement it, build it and verify the result.

### Scenario 4 — FPGA engineering

Inspect an FPGA project copy, analyze reports, identify issues and prepare an engineering progress report.

### Scenario 5 — Freelancing

Analyze client requirements, prepare a proposal, generate a task breakdown and draft a client response.

### Scenario 6 — Personal productivity

Review tasks, organize deadlines, generate a daily plan and prepare a progress summary.

### Scenario 7 — Multistep execution

Complete a complex task involving research, planning, file creation, execution, verification and reporting.

### Scenario 8 — Failure recovery

Validate cancellation, provider failures, interrupted execution, application restart, recovery and data preservation.

Record actual results, failures, limitations and corrective actions.

---

# Documentation and progress tracking

Maintain a living implementation dashboard in:

```text
docs/implementation-status.md
```

Use the following structure:

| Phase | Implementation | Offline verification | Live validation |
|---|---|---|---|
| Architecture assessment | Pending | Pending | N/A |
| Stability | Pending | Pending | Deferred |
| Conversational intelligence | Pending | Pending | Deferred |
| Memory | Pending | Pending | Deferred |
| Knowledge library | Pending | Pending | Deferred |
| Project intelligence | Pending | Pending | Deferred |
| LocalForge integration | Pending | Pending | Deferred |
| Hybrid intelligence | Pending | Pending | Deferred |
| Productivity tools | Pending | Pending | Deferred |
| Proactive assistance | Pending | Pending | Deferred |
| User experience | Pending | Pending | Deferred |
| Regression verification | Pending | Pending | Deferred |
| Final validation | Deferred | N/A | Deferred |

Update this document after every milestone.

Maintain sufficient implementation notes so another Codex session can resume the project without reconstructing previous work.

Record:

- Completed functionality.
- Modified components.
- Architectural decisions.
- Tests performed.
- Known limitations.
- Remaining work.
- Next implementation milestone.
- Outstanding authorization requirements.

---

# Definition of implementation complete

The implementation stage is complete when:

- The desktop application builds successfully.
- LocalForge remains operational under offline verification.
- All relevant audit findings have been addressed.
- Personal assistant capabilities are integrated.
- Memory and conversation persistence are functional.
- Knowledge retrieval is integrated.
- Project management is functional.
- Execution workflows are connected.
- Provider coordination is implemented.
- Productivity tools are integrated.
- Permission controls are implemented.
- Failure recovery is implemented.
- Offline regression tests pass, with any environmental skips explicitly documented.
- All outstanding live validation requirements are documented.
- A usable Windows development build is available.
- A comprehensive final validation plan is prepared.

Any incomplete capability must be explicitly reported.

## Final execution instruction

Begin with Phase 0 immediately.

Inspect the existing repository, establish the implementation baseline, create the roadmap and proceed autonomously through Phases 1–11.

Do not stop after producing a plan. Implement the functionality.

Do not repeatedly ask whether to continue to the next phase.

If a particular feature is blocked by an external dependency, document the blocker and continue with independent implementation work.

Prioritize functional completeness, reliability, personal productivity and maintainability.

Continue until the implementation is complete or a genuine blocker prevents further progress.

**Stop before Phase 12 and provide me with the implementation completion report, remaining limitations, runnable application location and proposed live validation sequence. Wait for my explicit authorization before beginning live validation.**
