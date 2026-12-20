# Final validation plan

The owner accepted Phases 0–11 and authorized all eight Phase 12 scenarios. See [Scenario 1](phase-12-local-qwen.md) and [Scenarios 2–8](phase-12-scenarios-2-8.md). The tests use managed local Qwen, disposable profiles, copied project files and offline controls. The [implementation report](implementation-report.md) describes the accepted scope. Keep user data and credentials out of logs. Stop on unexpected transmission, mutation, spend or lost state.

| Sequence | Validation after approval | Pass criterion |
|---|---|---|
| 1 | Personal assistant | Follow-ups, preferences and approved memories survive restart. Deleted and unrelated items stay excluded. |
| 2 | Research | Compare real technical sources and inspect each citation in Reader. |
| 3 | Software | Review exact objective and snapshot, implement on a copy, inspect patch and independent build/test results. |
| 4 | FPGA | Inspect copied project constraints and reports. Cross-check timing, utilization and report conclusions. |
| 5 | Freelancing | Compare client brief with proposal, tasks and unsent draft. |
| 6 | Productivity | Reconcile today's plan, upcoming deadlines, missed reminders and progress report. |
| 7 | Multistep | Trace authorized research, planning, creation, execution, independent verification and artifacts. |
| 8 | Recovery | Interrupt provider, cancellation, run and restore. Reopen twice, verify preservation and absence of duplicate jobs or stale approvals. |

No authentication, provisioning, controller run, publication or sending is implied by this plan.

## Run sequence and evidence

All scenarios have been exercised. Full agent execution still requires an isolated, qualified LocalForge runtime. The first pass used no external accounts, cloud models, sending, publishing, benchmark controllers or new machines. Preserve the original failures and label any scripted controls separately on a repeat.

1. Begin with a clean, separated validation profile and a recoverable local backup. Use local Qwen first. Save a preference, resume after restart, test a second project and remove the preference. Check the answer details. Only exercise Astra with explicit consent and a public standalone question. Confirm that a private follow-up stays local.
2. Select two approved technical sources, record their versions and ask for contradictions, requirements and a cited synthesis. Open each cited passage and check that the conclusion follows. Change a copy and test the stale-citation path.
3. Record a clean baseline commit and checks in a copied supported Python project. Review task and acceptance criteria. Reject a changed snapshot, then authorize one draft, review the plan and approve one run separately. Compare the published file list and diff with independent test output. Keep the original untouched.
4. Use a copied FPGA source tree and existing synthesis, timing and utilization reports. Compare reported WNS, TNS, clock and utilization values to the originals. Save a review document. Do not interpret text review as a synthesis run.
5. Use an approved client brief to create a proposal, a linked task sequence and a local reply. Open the generated document in its normal reader. Confirm that drafts stayed unsent and no unauthorized client details reached a remote provider.
6. Enter overdue, due and future items with prerequisites. Check local summaries, the read flag, recurring completion, missed-slot coalescing and cancellation across restarts. If account reads are separately authorized, exercise one reviewed request at a time, deny a second use of consent and check credential removal.
7. Start from the assistant, gather evidence, review an ordered task proposal, create a report, authorize a supported execution on a copy and independently verify the saved artifacts. Record the identifiers and each decision. A generated statement alone cannot pass this scenario.
8. Interrupt an answer and a disposable run. Reopen, inspect the partial turn, reconnect to the receipt and verify there is no duplicate work. Rehearse an interrupted restore on an expendable profile and compare the original and restored records over two launches.

For each scenario record the date, build digest, selected provider, authorized scope, redacted inputs, expected result, observed result, evidence path, elapsed time, resource cost, failure classification, corrective change and retest. Mark outcomes as passed, failed or blocked. Never include credentials, personal text or raw account payloads in the log.

## 20 December 2026 · Scenario 1 passed on retest

The authorized correction and two independent repeats passed 43/43 each. See [the live report](phase-12-local-qwen.md#verified-correction) for the model, changes, results and limitations. Stop before Scenario 2.

## 20 December 2026 · Scenario 1 original result

[Local Qwen personal assistant](phase-12-local-qwen.md) received a partial pass. Across two isolated runs, 29 local turns completed. The expanded run passed 40 of 43 checks. Continuity and memory passed. Time recalculation, showing intermediate steps and rewriting a reminder need attention. No further scenario or provider was tested. Pause for the owner's review.

## Offline prerequisites and observations

The following chronological notes include failures found during implementation. The final check supersedes those intermediate results. Live findings belong in a separate dated section after authorization.

- **1.3 and 1.4 · Assistant failures and profile** Baseline build-dev passed 6/6. After changes the service, coordinator and repository CTest suites passed. Python assistant fixtures passed 43 cases. Restore and new scheduler tests failed in the first combined run and remain open.

- **1.1–1.2 · Backup and sharing** Isolated WorkspaceTests passed 19 cases in 2.92 s. Covered two restarts, interruption, changed payloads, future schemas, both size limits and archive scans. Re-select an old archive to restage it.

- **5 and 9 · Workspace persistence** Combined build-dev Debug and 7/7 CTest suites passed in 35.39 s, including restart, reminders, recurrence, cancellation, project isolation and the corrected backup preflight. UI wiring is pending.

- **6 and 7 · Execution and routing** Qt execution suite passed 14 cases. Python passed 27 bridge and receipt cases and 57 assistant fixtures. No native or vendor tool invocation was tested. Only existing Python execution profiles are runnable.

- **2–4 · Conversation, memory and sources** Qt coordinator passed project switching, scope, expiry, rendering, chat and citation fixtures. Standalone MemoryBrowser passed 26 tests. The first offscreen render exposed a review dialog binding loop and two literal icon codes. Corrections await the integrated render.

- **8 · Local productivity and external review** Isolated Qt suites passed 12 productivity cases and 10 integration cases. Simulated transports only. Office formatting, embedded content and formulas are not preserved in text revisions.

- **10–11 · Desktop integration and first regression** First integrated pass completed 10/10 desktop suites in 62.63 s. Full engine pytest passed 1,325 with eight skips in 614.70 s (three pinned Ruff cases, four missing fixed .NET guest runner cases and one Windows symlink privilege case). Standalone synthetic search on 25,000 documents and 250,000 passages found all 100 targets in the first five with 24 ms warm p95.

- **5–6 and 9 · Reviewed plans and LocalForge import** Migration, PersonalWorkspace and Coordinator passed the targeted run. New bridge fixtures passed 62 Python cases and 15 Qt execution cases. Fixtures reproduced a redundant reconnect during review, now guarded. Changed input, moved HEAD and missing consent produced no ref in disposable Git repositories.

- **2–4 and 10 · Citation recovery and search** Integrated Debug build and all 11 CTest suites passed in 78.66 s, including 14 offscreen surfaces. Added fixtures for changed and unlinked citations and for discovering a source outside the first 200. The separate Office run passed 28 browser cases and 14 productivity cases.

- **5, 8 and 9 · Reports and local routines** Debug build and all 11 desktop suites passed in 79.06 s. The file creation signal was checked across all seven formats, before and after apply and undo. The suite includes the new slide ordering and malformed Office cases.

- **3 and 11 · Final offline verification** Final Debug CTest passed 11/11 in 79.53 s. All 14 isolated screens rendered again without Qt on PATH. The only opt-in live Qt case stayed disabled. LocalForge passed 1,339 tests with 8 environmental skips in 601.83 s. CLI and MCP help succeeded. Standalone SQLite search found all 100 exact targets in the top five with warm p95 of 22 ms. No live validation ran.
