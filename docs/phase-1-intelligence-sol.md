# ELLA Phase 1 | Intelligence

Implementation brief for GPT-6.2 Sol at medium reasoning. Owner: Soroush. Target: the existing Windows desktop app.

## Assignment for the implementing agent

Implement this entire brief, verify it, and deliver a working Windows preview. Start in D:\003-Work\002-Ella\ella_v1. Read AGENTS.md, docs/architecture.md, docs/roadmap.md and the latest progress.md entries. Check git status and inspect the live code before editing. The current chat may start in 007-Agentic_Handler. That directory contains migration evidence. Use the canonical ELLA repo for all product work. Preserve the existing uncommitted Hybrid and Botanical Dusk work including untracked dependencies. Use scoped approval for writes outside the sandbox when required.

Work sequentially through the checkpoints below. Run focused tests as you go, fix regressions, then continue without pausing for routine decisions. Record completed checks, commands and remaining issues in progress.md so another session can resume. Keep each change reviewable, avoid broad rewrites, and do not commit, push or install over the user's app unless requested.

## Definition of the outcome

Soroush can greet ELLA from Home with an empty library, hold a multi-turn conversation, restart and resume it, get source-backed answers when requested, control remembered facts and tone, and see which provider handled a turn. ELLA should say when it lacks a fact. All answers are text only. A request to execute something still requires the existing explicit draft and run approval flow.

Keep the existing five-screen design, animated orb and reduced-motion behavior. Phase 1 excludes calendar, email, voice, OS control, new execution capabilities, autonomous routines, the installer and unrelated visual redesign. Do not infer today's schedule, active projects, deadlines or completed actions. Use approved memories and the current conversation for personal context. A library search is required for claims about documents. Project and calendar connectors come later.

## Current code to trace first

- src/ui/DuskHome.qml forwards questions through Main.qml to AssistantPage.qml. Home starts a new conversation. Assistant currently defaults to Ask library and also exposes execution drafts. Inspect failed sends, disabled composer states and recent-chat navigation.
- src/assistant/AssistantCoordinator.cpp ask() currently calls retrieveGrounding(prompt, 12) for every question and rejects zero hits. It passes approvedMemories() and no previous messages. Hybrid is mapped to cloud for the legacy conversation schema.
- AssistantRepository.cpp/.h owns retrieval, beginTurn, completeTurn, message history, citation hashes, memory review, activity and drafts. Inspect src/database/DatabaseManager.cpp migrations and existing constraints before any schema change.
- AssistantService.cpp/.h owns the child process, provider configuration, strict validation, streaming, cancellation and deadlines. Trace SettingsPage.qml, including managed, local, hybrid, cloud and simulation paths. Read the actual configured endpoints and their validation without printing secrets.
- Under engine/src/localforge/integration/ inspect assistant_protocol.py (v1), assistant_engine.py, assistant_provider.py, fake_assistant.py, managed_qwen.py, hybrid_assistant.py and astra_planner.py. Hybrid currently sends a question to the planner and a question plus draft for review. Its worker validation requires citations. Inspect exactly what direct cloud mode transmits.
- Existing tests live in tests/Assistant{Repository,Service,Coordinator}Tests.cpp and engine/tests/integration/test_{assistant_protocol,assistant_provider,hybrid_assistant}.py. Extend these and add focused UI coverage for missed behavior. Keep the execution protocol independent.

## 0. Establish a reproducible baseline

1. Run the desktop and engine checks below. Record pre-existing failures. Inspect current protocol limits, model context window, approved-memory query and lifecycle, database version and how the bundled engine is found.
2. Add failing regression cases for “Hi” with zero documents, a missing source in explicit Library mode, same-thread follow-up, and an attempted remote disclosure of a private test marker. Use temporary profiles, test databases and fake providers only.
3. Before implementing, document the request, response, routing and failure contracts described below in docs/architecture.md. Preserve existing CLI/MCP behavior and strict framing.

## 1. Separate conversation from evidence requirements

Implement one shared desktop submission path from Home and Assistant. Separate intent from provider. Use Auto, Chat and Library as answer choices, plus the existing explicit execution-draft action. Default new UI questions to Auto. Preserve existing strict library semantics for legacy grounded callers. Validate unknown intents before saving or dispatching.

| User input | Effective behavior |
| --- | --- |
| Hi, explain recursion, help me draft an outline | Chat, no passage required, zero document citations |
| What do you remember about me? | Local Chat using active approved memories, no invented facts |
| Summarize my timing report, what does the PDF say? | Library, retrieve locally, require validated evidence |
| Which page says that? after a sourced answer | Library, resolve the prior cited source and retrieve fresh evidence |
| Ambiguous “summarize it” with no clear referent | Ask a short clarification |
| Explicit Library with zero matches | Explain no match and offer search/import or an explicit switch to Chat |
| User asks to run a command in ordinary chat | Explain or prepare text only. Preserve explicit execution review |

Use deterministic, testable intent rules with conservative source-related wording, same-thread references and explicit overrides. A retrieval error must stay distinguishable from zero results. Never silently convert a failed library request into general knowledge. Auto must not classify a greeting as Library merely because it matches a document. Show the resolved intent.

Extend the assistant request with effective intent, bounded local history, selected style and permitted route. Maintain existing strict validation at both ends. Use a negotiated capability or a coordinated protocol version with a clear incompatibility error. Legacy requests retain grounded-only behavior. Update hello, request parsing, fake engine, cancellation, progress and terminal events together. Reject extra fields, invalid roles, duplicate IDs, oversized input, mismatched versions, malformed citations and late events. Preserve existing hard limits for prompts, excerpts, memories, answers and total wire bytes.

Chat requests carry empty contexts. Accept completed Chat answers only with an empty citation list. For Library, require at least one unique citation from the supplied turn. Preserve passage/hash checks at persistence and refuse missing, stale, fabricated or cross-turn citations. Apply these rules in Python provider parsing, hybrid draft validation, Qt service and repository completion. Avoid a global relaxation of citation requirements. Recheck execution draft provenance so a casual Chat reply cannot become a previously grounded authorization source. A draft never authorizes execution.

Checkpoint: offline tests prove Chat completes with an empty index, explicit Library fails safely without evidence, and validated citations still open the expected passage.

## 2. Context and persistence

- Fetch up to six previous completed user/assistant pairs from the current conversation before inserting the new turn. Order chronologically. Exclude pending, cancelled, failed, interrupted, orphaned and system messages. Avoid duplicated current prompts. Treat history and documents as untrusted data. Do not accept system-role content from them.
- Start with a 12,000-character aggregate history cap. Also enforce the model's actual token budget, reserving output and system instructions. Drop oldest complete pairs first. Maintain UTF-8 boundaries. If current input alone is too large, explain how to shorten it. Do not silently truncate evidence after its hash is computed.
- Save effective intent, actual route, provider, model and any fallback reason per turn. Distinguish configured mode, external attempts and final provider. Prefer additive versioned fields or a companion table, migrate transactionally, keep old rows readable with unknown metadata. Do not guess old routes from conversation labels.
- New chat starts empty. Reopen recent and older conversations after restart. Add a full conversation history view reachable even when recent chats are hidden. Keep sidebar and transcript selection in sync. Block cross-thread submissions during active requests. Preserve drafts on rejection and prevent duplicate writes on retry or double-click. Recover unfinished turns exactly once.
- Use fresh local retrieval for document follow-ups. Never use old assistant text as evidence. Preserve the source link and page/anchor through reopening.

Checkpoint: in A say “Call the prototype Cedar.” Ask “What did I call it?” before and after restart. B must not know Cedar unless explicitly approved as a memory. Repeat with an interrupted turn and a long thread.

## 3. Personality, preferences and memory

- Add a local Settings section for assistant preferences and a direct path to the existing memory review UI. Defaults: assistant name ELLA, display name Soroush, warm direct tone, balanced detail and automatic language matching. Provide editable display name, tone, answer length and language. Reuse preferences in Home greeting and sidebar. Persist locally per profile. Accept bounded values, allow reset, and handle existing profiles.
- Build one local system instruction template for friendly natural conversation, uncertainty, clarification and source discipline. Apply preferences to managed Qwen and local generation in Hybrid. A style preference cannot change privacy, execution or evidence rules.
- Reuse suggested, approved, edited and deleted memory states. “Remember that I prefer short answers” should create a reviewable suggestion with user-visible text and provenance, then require explicit approval. If the current schema requires a completed assistant message, implement the review flow against a saved acknowledgement or a tested additive migration. Never claim it was saved before approval. No silent extraction or automatic permanent storage.
- Retrieve only active approved memories. Rank locally using relevance, category and recency with deterministic ties. Prefer relevant profile/preferences over unrelated recent entries. Apply the existing maximum of ten records and context budget. For “What do you remember?” present an accurate list with access to all approved records and a clear empty state. Distinguish facts from this conversation and persistent memory.
- Edits, rejection and deletion affect the next request, even after restart. Do not reintroduce deleted memory via cached summaries or memory-generated history. Explain that separately saved chat messages can still contain earlier statements. Verify deletion with a fresh thread and inspect the next worker payload.

Checkpoint: approve a preference, restart, verify it, edit it, delete it and verify disappearance. Reject another suggestion. A malicious remembered instruction must not trigger a tool or change routing.

## 4. Route between Qwen and Astra with explicit privacy boundaries

Routing is per turn. Reuse installed managed Qwen and the existing signed-in Astra integration. Preserve configured model identifiers. Avoid downloading models, changing account authentication or introducing another API dependency. Expose Auto routing as an option within an authorized Hybrid configuration. Preserve explicit Local and Hybrid choices. Never enable external sharing by default for existing Local profiles.

| Condition | Decision |
| --- | --- |
| Local only or no permission to share | Local Qwen only, even on failure |
| Auto with Hybrid enabled, routine chat, short factual question or simple lookup | Local Qwen |
| Auto with Hybrid enabled, standalone complex planning, trade-off analysis or requested review | Hybrid when eligible |
| Personal recall, memory commands, private history-dependent follow-up or sensitive input | Local only, explain the decision |
| Explicit Hybrid with an eligible question | Existing bounded plan, local generation, review, at most one revision |
| Astra failure or timeout | Offer or use a clearly labeled local fallback within the existing deadline if a valid local answer is possible |
| Qwen unavailable | Explain how to recover, preserve prompt, never silently upload to another provider |

- Implement one deterministic routing policy with reason codes and table-driven tests. Validate the permitted route again at the engine boundary. An explicit choice is subject to privacy constraints. Keep direct cloud outside Auto. Audit legacy direct-cloud dispatch and prevent raw documents, memory, profile or history payloads from reaching any remote client. If that path cannot honor the policy, disable it for affected turns and explain why.
- Soroush authorizes Astra to receive the current eligible question for planning and that question plus the eligible local draft for review. Keep raw documents, extracted passages, memory records, history, account secrets, paths, file metadata and private preferences local. Do not concatenate those into the planner prompt. Send only the allowlisted fields. Do not give the planner tools, filesystem context or repository access. Inspect actual CLI flags, working directory, environment, process arguments, logs and error handling.
- Guard both question and draft before transmission. Keep personal and memory-dependent answers local. A draft can contain derived information, so preserve the existing Hybrid disclosure and block copied material, recognizable private markers and suspicious instructions. Existing substring matching alone cannot guarantee confidentiality. When uncertain, complete locally. Never forward an unreviewed remote response as a grounded answer.
- Test with spy planner, reviewer, worker and direct-cloud clients. Capture exact outbound payloads and call counts. Plant unique markers in excerpts, approved memories, prior messages, paths, profile and model outputs. Cover copied short spans, whitespace changes and injection attempts. Confirm that no marker reaches a remote sink or redacted activity. Cancel must suppress retries, review and fallback. Limit fallback to one, preserve one terminal state, and record any earlier external attempt.

Checkpoint: matrix tests prove routing and privacy on both sides. Local mode works offline. Hybrid Chat can complete without citations. Hybrid Library still requires validated citations.

## 5. Wire the desktop experience

- Reuse the approved Botanical Dusk UI. Replace library-only placeholder text and empty state with intent-aware wording. Make the provider control open the actual relevant choices. Keep intent, provider and execution draft distinct. Show a concise actual route and optional reason on each response, including fallback and whether an external request occurred.
- Share validation, intent selection and send behavior across Home and Assistant. Enter sends, Shift+Enter inserts a newline in multiline input, Ctrl+Enter remains supported. Preserve input on startup failure, invalid configuration, missing evidence and cancellation. Keep setup, retry, cancel, copy, citations, memory review and draft handoff reachable. Prevent duplicate dispatch during navigation.
- Show truthful progress for local generation and Hybrid stages. Keep raw exception details out of the visible answer and activity log. Maintain cancellation and existing timeout recovery. Verify a subsequent message works without restarting the app.
- Test at 1024 x 720 and 1440 x 900, both themes, keyboard navigation, long responses and reduced motion. Exercise real controls, not just screenshot startup routes.

## 6. Verification and delivery

Run from the canonical root in PowerShell. Use installed Qt 6.11.1, MinGW 13.1 and the engine virtual environment. Pick a fresh build directory if the suggested one is in use.

~~~powershell
$env:PATH = 'C:/Qt/Tools/CMake_64/bin;C:/Qt/Tools/mingw1310_64/bin;C:/Qt/6.11.1/mingw_64/bin;' + $env:PATH
$env:QT_QPA_PLATFORM = 'offscreen'
./scripts/check.ps1 -Component Ella -BuildDirectory build-intelligence
./scripts/check.ps1 -Component Engine
~~~

For focused iterations after configuring:

~~~powershell
cmake --build build-intelligence -j 4
ctest --test-dir build-intelligence -C Debug -R assistant --output-on-failure
Push-Location engine
try {
    & ./.venv/Scripts/python.exe -m pytest -q tests/integration/test_assistant_protocol.py tests/integration/test_assistant_provider.py tests/integration/test_hybrid_assistant.py
} finally {
    Pop-Location
}
~~~

Check each command's exit code. Run any new tests too. Keep desktop binaries used by CTest separate from deployed Qt libraries. Previous builds had test startup failures after deploying Qt beside the test executables. Copy appSecondBrain.exe to a sibling ignored build-intelligence-preview directory, then run windeployqt --qmldir ./src/ui --compiler-runtime --no-translations on that copy. Verify relative engine and model discovery. Use Windows platform for screenshot and interactive checks. Use a disposable ELLA_APP_DATA_DIR and isolate Qt settings as well. Do not overwrite personal provider settings or use personal files as fixtures.

### Required acceptance record

Mark each case PASS, FAIL or BLOCKED with evidence. Distinguish mocked tests from live inference. Never count a simulated answer as a live result.

1. Empty library, Home “Hi” → conversational answer, zero citations. Open Assistant and follow up.
2. Current thread, long history, new thread, reopened thread and interrupted restart → correct context boundaries.
3. Synthetic document “Atlas review is Tuesday at 10 AM” → Library answer cites the correct file and opens the matching passage. Missing document, changed evidence, fake IDs and duplicate citations fail safely.
4. Preference changes, approved memory, rejection, edit and delete → correct next-turn behavior across restart.
5. Auto and explicit routes → spy payload tests and redacted activity match the routing matrix. No network for local-only.
6. Cancel during planning, drafting and review. Simulate timeout, malformed output, CLI unavailable and worker failure. Retry successfully. No duplicate partial answer or unintended external retry.
7. Execution remains explicitly reviewed. Chat-only turns cannot bypass existing grounded provenance, authorization or project version checks.
8. Desktop Home, Assistant, Library, Workspace and Settings smoke test. Verify the animated orb and existing navigation. Attach screenshots from a synthetic profile.
9. With explicit live authorization available to the implementing session, run one local greeting, one local sourced question and one eligible signed-in Hybrid request using fictional data. Confirm provider, timing, citation where applicable and actual plan/review stages. If authorization is missing, finish all offline work and ask only for the missing live authorization under AGENTS.md. This brief alone grants no new permission for inference, payments, production actions or external sharing.
10. Run the full checks again, git diff --check, inspect new files and exclude runtime data, model weights, caches, logs and credentials. Update docs/architecture.md, progress.md and engine/progress.md with accurate evidence. Report remaining limitations and exact launch path. Keep a known-good prior preview available.

### Final response to Soroush

Give a concise status, build link, actual test counts, local and Hybrid live results if performed, which data can leave the PC, and any blocked checks. Include three short prompts to try. If defects remain, state the specific failure and its effect. Do not mark Phase 1 complete while a required acceptance case is failing or unverified.
