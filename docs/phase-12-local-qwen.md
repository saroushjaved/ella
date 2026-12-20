# Phase 12 · Local Qwen personal assistant

**20 December 2026 · Scenario 1 passed on two consecutive fresh profiles. Scenario 2 has not started.**

## Verified correction

The owner authorized remediation and a local Qwen repeat. Both final runs passed **43/43 checks** using exactly the same prompts and assertions as the previous 40/43 run. Each test exercised the Qt desktop services, SQLite and managed Qwen3.5-9B-Q4_K_M in a disposable profile, with two process restarts. All 34 responses were local, with zero recorded external attempts. The full response text matched across runs. No sign-in, real agent execution or external provider was involved.

| Failed behavior | Observed after correction |
|---|---|
| Updating a time allocation | Changing notes from 8 to 13 minutes left 20 minutes for practice. The answer retained the session name and remained correct after restart. |
| Showing the calculation | Qwen explained both subtractions in order, giving 45 − 12 = 33 and 33 − 13 = 20 minutes. |
| Revising an earlier draft | Qwen wrote “Don't forget to pack your red pencil before heading to the Monday workshop!” The old item and day were absent. No task or routine was created. |

The Python adapter now separates chat instructions from grounding and citation requirements. It treats edits as text revisions, puts the current question after history and supplies checked arithmetic from retained user inputs when the calculation fits the context budget. The arithmetic helper handles bounded integer subtraction and explicit allocations in a single time unit. Qwen writes the final answer. Arbitrary math and unit conversions have no guarantee from this helper.

An intermediate retest (`build-dev/qwen-personal-retest1.jsonl`) caught reuse of a deleted preference from an old assistant answer and an invalid response to a number-only request. The rebuilt repository filters obsolete memory-dependent replies from automatic history and summaries while preserving the transcript. The managed output schema now requires a nonempty answer string. After deletion both final runs returned UNKNOWN in the original chat, in a new chat and after restart. The direct subtraction returned 20. The updated builds also passed the previous approval, edit, project isolation and archive checks.

| Evidence | First final run | Confirmation |
|---|---|---|
| Local log in `build-dev` | `qwen-personal-retest2.jsonl` | `qwen-personal-confirmed.jsonl` |
| Turns and assertions | 17 turns, 43/43 | 17 turns, 43/43 |
| Median submission to completed turn | 962 ms | 938 ms |
| Range, including first inference after each launch | 576–5,332 ms | 559–5,055 ms |

The desktop regression passed 11/11 CTest suites in 83.20 seconds (`build-dev/scenario1-full.tests`). All 73 focused offline Python checks passed. This was a focused rerun of the assistant suites. The full engine baseline remains in the [offline report](implementation-report.md). Both Qwen and the driver exited. The test used the application services directly, without GUI interaction.

The rebuilt `build-dev/appSecondBrain.exe` has SHA-256 `85DC0DE1F04DDA68B98516C353804167F57D0F2B96747DEADA917F75BC918E0A`. The linked `libellaCore.a` has SHA-256 `F0788815FEB69C6A05ECE0B152DC161EC529DB9FEB26D5088B98F516A09A234B`. The Python changes are in the same checkout. Keep the checkout, development executable and virtual environment together.

## Original run · 40/43 before the fix

ELLA restored conversations and preferences and kept unrelated memories out of the tested requests. The model made a repeatable arithmetic error and refused a straightforward edit to a draft. The findings below led to the corrections above. The owner authorized only the local Qwen personal assistant check. No later scenario has started.

## What ran

Two isolated runs used the development build's actual `AssistantCoordinator`, `AssistantRepository`, `PersonalWorkspace`, `AssistantService`, SQLite storage, Python assistant bridge and managed llama.cpp worker. The [opt-in validation driver](../tests/LocalQwenPersonalValidation.cpp) links the desktop core. This checks the running assistant services through their Qt interfaces. It does not test typing or clicking in the graphical application.

Each run used a new temporary profile with a baseline database copy, fictional details and no prior chat. Three successive processes reopened that profile, each launching a new local Qwen worker. The temporary profile was removed at the end. The main user profile, real documents and external accounts were excluded. Both the driver and llama-server were gone after the run. No application code, provider prompts, routing or model settings in the user's profile were changed.

| Observation | Result |
|---|---|
| Provider | Qwen3.5-9B-Q4_K_M, llama.cpp b13171, RTX 5060, 24 of 33 layers selected for GPU, 16,384 token window |
| Preflight | The pinned model, runtime archive and server passed the repository checksum check. |
| Live answers | 12 in the initial run and 17 in the expanded run. All 29 completed with the expected local provider and model. ELLA recorded zero external attempts. |
| Expanded run | **40 of 43 checks passed**. All 17 turn-context checks passed. Three answer-quality checks failed. |
| Latency | Expanded run median 957 ms, range 548–6,134 ms from submission to completed turn. The run took about 36 seconds, including process restarts. Several prompts required just one word. |
| External cost | No paid requests. No Astra, account access, LocalForge agent, real scheduling, controller or provisioning. |

## Observed behavior

| Test | Result |
|---|---|
| Personalization | Greeted the fictional user as Mira. Name, short response preference, metric units and local route survived restart. |
| Conversation continuity | Reopened the selected conversation and verified the last answer against stored text. Qwen recalled the exact session name Larkspur-47 and the revised 13-minute notes allotment. A fresh unrelated conversation did not identify that session. |
| Chat management | Renaming, title and message search, switching, archiving, reopening after restart and restoring the original chat passed. |
| Approval | Before approval the model replied UNKNOWN about the notebook color and received no saved memory. After approval it received one memory and answered vermilion in a new chat. It repeated the preference after a process restart. |
| Isolation | In a second workspace the personal chat and memory were absent. The model received no personal memory and answered UNKNOWN. |
| Edit and delete | Changing the color to turquoise changed the answer. After deletion, the expanded run returned UNKNOWN in the existing chat, in a new chat and after a second restart. No deleted memory ID was present in the input trace. Deletion leaves historical conversation text intact. |
| Everyday writing | Drafted a short Friday reminder about packing a blue sketchbook. A follow-up asking for Monday and a red pencil failed. No routine or task was created. |

## Three failed checks in the expanded run

1. **Revised arithmetic.** In both runs, the original answer correctly allocated 25 minutes from 45 minus 12 minus 8. Changing notes from 8 to 13 minutes produced **24 minutes** instead of **20**. Qwen repeated the correct inputs in its wrong answer. After restart it repeated 24 in the first run and answered 20 in the second. A fresh calculation yielded 20.
2. **Requested calculation steps.** When explicitly asked to show both subtractions, Qwen returned the correct final 20 in the expanded run but omitted the requested intermediate 33. It also added unnecessary caveats about supporting excerpts during ordinary conversation.
3. **Draft revision.** The model had the prior answer in context, but treated a request to rewrite a sentence as a request to modify a stored reminder. It refused to produce the revised text. This was a conversational failure. No scheduling permission was requested or granted.

The repeated inputs, saved transcript, context counts and cross-project checks support a distinction between retention and how Qwen used the information. The precise cause is unconfirmed. One hypothesis worth testing is that the managed transport adds evidence and citation instructions even to ordinary chat. A future retest should keep those instructions for grounded requests, separately test plain conversation, verify both calculations, and require the revised reminder to contain only the new details. No corrective prompt or product change was applied during validation.

## Evidence and reproducibility

- Workspace `codex/ella-unified-workspace`, uncommitted implementation on base `2eb017a`. The Windows application digest matched the [offline build report](implementation-report.md).
- SHA-256 of the linked `build-dev/libellaCore.a` was `32CAA45CF85196AE4885B66555DC8DB1DD4A087C2DF353D34D8F7FC837072F1F`.
- Local synthetic logs remain in `build-dev/qwen-personal.jsonl` and `build-dev/qwen-personal-check.jsonl`. These are ignored build outputs. The initial archive check used a search phrase that occurred in a second chat. The expanded run checked the exact conversation ID instead. It also scored identifier recall and arithmetic separately. The two check totals are not directly comparable.
- The test executable is separate from CTest. For a future authorized repeat, use the same MinGW build with `ellaAssistantCoordinatorTests` compiled, then run the following in PowerShell from the repository root. Exit code 2 indicates failed assertions on a completed run. Exit code 1 indicates a failed prerequisite or execution error.

```powershell
& .\scripts\setup-local-qwen.ps1 -VerifyOnly
Set-Location build-dev
& 'C:\Qt\Tools\mingw1310_64\bin\c++.exe' -std=gnu++17 -g '@CMakeFiles/ellaAssistantCoordinatorTests.dir/includes_CXX.rsp' ../tests/LocalQwenPersonalValidation.cpp -o ellaLocalQwenPersonalValidation.exe '@CMakeFiles/ellaAssistantCoordinatorTests.dir/linkLibs.rsp'
& .\ellaLocalQwenPersonalValidation.exe --live-local-qwen
```

The owner subsequently authorized [Scenarios 2–8](phase-12-scenarios-2-8.md). This page records the earlier personal-assistant run.
