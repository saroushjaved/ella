# Phase 12 validation · Scenarios 2–8

**20 December 2026 · Windows development build**. The owner authorized the remaining scenarios following [Scenario 1](phase-12-local-qwen.md). Every scenario was exercised. Live LocalForge execution remains unverified. No product code was changed for this pass.

| Scenario | Result | Evidence and remaining work |
|---|---|---|
| 2 · Research | Passed | Local Qwen compared two technical documents. Both Reader selections matched the cited content. A changed copy could no longer be used for follow-up. |
| 3 · Software | Blocked for live execution | The feature compiled on a copy and improved the independent test result from 4/7 to 7/7. Stock runtime admission failed before a worker could start. |
| 4 · FPGA | Partial | The adapter and source checks passed. Qwen misread hold slack on the raw table. Labeled values improved the numbers, but a term remained wrong. |
| 5 · Freelancing | Passed on a fictional brief | A readable DOCX, four linked tasks and a local reply matched the terms. Nothing was sent. |
| 6 · Productivity | Partial | All 29 task and scheduler checks passed. Chat alone counted 1/3 complete. Attaching the current task register yielded 1/8 and the correct deadlines. |
| 7 · Multistep | Blocked for live execution | Research, planning, handoff, file creation, Git integration and verification were exercised. The execution replay used a scripted worker and guest. |
| 8 · Recovery | Partial | Cancellation and checkpoint recovery passed. Worker reconnection, desktop history and restore cleanup each showed a defect. |

## Test boundary

- Branch `codex/ella-unified-workspace`, base `2eb017a` with local changes. Qt 6.11.1, MinGW 13.1, Debug, Python 3.12.12. The production desktop library powered the opt-in drivers. The restore tests launched the actual application. The research test also loaded the actual offscreen QML Reader. Other checks used services and the process boundary.
- `build-dev/appSecondBrain.exe` SHA-256 `85dc0de1f04dda68b98516c353804167f57d0f2b96747deada917f75bc918e0a`. `build-dev/libellaCore.a` SHA-256 `f0788815feb69c6a05ece0b152dc161ec529db9feb26d5088b98f516a09a234b`. Same binaries as the personal-assistant retest.
- Managed `Qwen3.5-9B-Q4_K_M` through the local b13171 server on loopback. The live answer stages used 24/33 GPU layers. A reopen check used CPU. API spend was zero. No cloud inference, account connection, client communication, project publication, VM provisioning, synthesis, benchmark controller or production schedule ran.
- Isolated settings, databases and disposable copies. Input and output hashes, task and message IDs and timings are in the ignored `build-dev` logs below. Durations for Qwen stages measure service work after startup. Scripts retain synthetic or technical evidence locally. The original project trees were unchanged.

## 2 · Research

The inputs were the repository's [format reference](supported-formats.md) and [optional components guide](optional-components.md), with SHA-256 prefixes `3031bc972e20` and `59e1a8dee7a9`. Qwen distinguished searchable text PDFs from metadata-only scanned PDFs, identified the OCR requirement and explained that the core stays available. It reported no conflict about OCR. An explicit follow-up supplied the missing setup detail, including the **Choose local tool** control.

The Reader selected offsets 0–1762 and 0–2842. Both selections matched the full cited hashes after translating Qt selection line separators to newlines. The initial harness compared the two representations literally and was corrected. After replacement and reindexing, the stale citation was refused before sending another request. The saved research summary reopened correctly. Evidence is in `p12e-research.jsonl`, 9/9 checks in 15.097 s, and `p12-qwen-research-checked.md`.

## 3 and 7 · Software feature and multistep trace

The two scenarios share one feature, `P12-DAYS-01`. The production arithmetic helper was copied into an isolated Git project. The source hash was `a6e545e4bf54fc138fe56e00da16582cad5736ac8e7e28089d0aefdf6ff9c3c6`. The initial seven checks covered allocation, changes and controls including existing units and dates. Compilation succeeded and three cases failed. The requested behavior was 5 days left from 10 after 2 and 3 days, then 6 left after revising the first allocation to 1 day, with mixed units rejected.

1. Qwen cited the existing unit regex. Its first prose suggestion contained a redundant alternative. The reviewed replacement added only `|days?`. The harness rejected any other candidate. `p12c-days.jsonl` records 6/6 checks in 8.876 s, including prerequisite enforcement and rejection of a second handoff. The initial attempt used the protected profile for file output. ELLA refused it. A separate export directory succeeded.
2. The coordinator created draft `draft-12aa46b4-f58e-4af8-a93e-c071a52bdff6` from cited message `message-84a43706-d0b6-43de-82b8-c08df15e2471`. The driver saved a reviewed three-task sequence, previewed and reopened `p12-qwen-days.md` and `p12-qwen-unit.txt`. Their hashes bind the assistant evidence to execution run `0817c0`. The handoff between the two test drivers was explicit.
3. Stock LocalForge imported the copy, rejected a stale version and accepted the reviewed operator plan. Automatic planning and the separately approved run stopped with `execution_failed`. Construction found no `assets/build` in the isolated state root. The required M6 manifest, dedicated llama build and guest runner were absent there. The profile selects Qwen2.5-Coder-7B and Windows Sandbox. The managed chat installation cannot satisfy this configuration. No production worker attempt began. This establishes a missing test prerequisite, with no conclusion about other machines.
4. The fallback used the real authenticated local process boundary, durable receipts and Git with scripted model and guest responses. After interrupting the owner and separately approving recovery, operation `7a60ca83-ee08-4cce-abf3-92d7597f2489` integrated one file once on the temporary ref, `7bdaeba3` to `b10cfd66`. An independent process compiled the integrated bytes and passed 7/7 pytest checks. The reviewed single-line change matched the resulting diff. The source repository did not receive the feature.
5. See `p12-execution/0817c0/validation.md`, `summary.json`, `p/constructor.json`, `r/change.patch` and `r/independent/checks.json` under that run. Total 36.390 s, including 7.671 s stock, 17.547 s recovery replay and 10.453 s cancellation replay. A qualified runtime on an isolated execution host is still required for a live agent verdict.

## 4 · FPGA review

The test copied the ZCU102 project description, referenced FFT SystemVerilog, clock XDC, synthesis utilization, implementation timing and utilization reports. The engineering adapter inspected the copied source and reports. Qwen received selected timing, clock and resource rows. The three runs record input hashes. The existing project reports establish these values.

| Measurement | Verified value |
|---|---|
| Clock | 10 ns, 100 MHz |
| WNS / TNS | +4.701 ns / 0.000 ns |
| WHS / THS | +0.012 ns / 0.000 ns |
| Worst pulse-width slack | +3.498 ns |
| Setup, hold, pulse failures | 0 in each group |
| Implemented resources | 7,487 LUTs, 8,829 registers, 12 block RAM tiles, 6 DSPs |

All reported user constraints were met. **Review the hold paths first** because 12 ps is the smallest remaining margin. The synthesis wrapper lists black boxes. Its zero LUT count cannot represent whole-design utilization.

The raw-table answer substituted pulse-width slack for hold slack, treated zero TNS as the smallest margin and missed the black boxes. Explicit column labels restored the correct WHS, but the first retry omitted TNS. A second structured question produced all numeric values. Its answer expanded WPWS incorrectly as “Worst Positive Wait Slack.” The report's pulse-width checks independently identify that value. The final 18/18 automated checks did not catch that terminology error. Use the reviewed values above. No toolchain rerun was attempted.

Evidence includes `p12e-fpga.jsonl` (13.249 s), `p12f-labeled.jsonl` (10.905 s), `p12g-review.jsonl` (15.679 s) and the respective `p12-qwen-fpga*.md` drafts. Each draft passed save and reopen checks. The first two are retained as failure evidence.

## 5 · Freelancing

A fictional client requested a Python CSV validator, tests and README for USD 480 within five business days of sample receipt, excluding deployment. The proposal covered all terms. Four dependent tasks began with obtaining the missing sample. The local reply confirmed cost, trigger and turnaround and requested the sample. It included a separate greeting. The service rejected starting the last task early. After restart the reply hash matched and all four tasks remained. The generated `p12-qwen-proposal.docx` reopened in ELLA's document extractor and independently in python-docx. No mail provider was connected. Evidence is in `p12d-client.jsonl`, 11/11 in 12.602 s plus 0.013 s after restart.

## 6 · Productivity

The production scheduler processed seven synthetic tasks across five processes, coalesced five missed slots, enforced dependencies and delivered exactly once after 59.991 s. Calibration recurred on 25 December, bringing the total to eight. The saved report matched the service output. Read flags and cancellation survived restart. A future date was advanced explicitly. `p12-productivity-20261220-170735.jsonl` records 29/29 checks in 61.160 s.

Qwen correctly placed calibration before verification and included the 23 and 27 December deadlines. On the next turn it omitted in-progress notes, counted only three tasks and supplied 21, 23 and 25 December. The actual next deadlines were 23, 25 and 27 December. A fresh matching task register built through the service, including its status report, corrected all three errors when attached to the question. See `p12d-daily.jsonl` (12.965 s) and `p12e-grounded.jsonl` (8.603 s). The two tests distinguish conversational recall from an explicitly supplied current register.

## 8 · Recovery

- **Provider.** Cancellation produced one interrupted turn. Terminating only the validation process's own managed llama child yielded `provider_failed` while the service still advertised availability. An immediate new request failed with `worker_disconnected`. A repeat waited for process exit. The service remained unavailable after 7.3 s. Explicit reconnect restored local answering. See `p12f-recovery.jsonl` and `p12g-recovery.jsonl`. The latter passed 11/12 checks.
- **Chat process.** Delaying consumption of remaining answer chunks allowed the real checkpoint timer to save 512 characters. The disposable process exited abruptly. Two restarts preserved the exact partial hash and prior outcomes. One recovery event was recorded and a fresh prompt succeeded. Service stages took 16.533, 14.198, 0.020 and 3.995 s. The delay makes a short checkpoint window testable.
- **Execution.** Both replay branches reopened twice with no duplicated work or stale approval. Pause, resume and cancel retained the original ref. However, closing the Qt observer recorded a failed job while the authenticated owner still reported the same operation running. See `r/observer-check.json` and `c/observer-check.json` in run `0817c0`. Trust the receipt and reconcile the operation ID before retrying.
- **Restore.** The real desktop was stopped partway through restoring 96 notes. Valid replay retained all notes, chat, memory, tasks and the prior database snapshot. Damaged replay preserved the current database and original notes. Both rejected concurrent launches and retained 96 distinct completed index jobs over two launches. Residue varied with interruption timing. `p12-restore-retest.jsonl` left two unlinked notes after damaged replay. `p12-restore-confirmed.jsonl` recorded 291 successful checks in 12.000 s but found a temporary file on valid replay and one unlinked archive copy on damaged replay. The failure was confined to disposable data.

## Follow-up and reproduction

First add a regression for the HTTP failure arriving before worker exit. Keep the service unavailable until the managed worker can accept a fresh request and never replay the failed turn. Then reconcile observer history with the durable operation and make restore cleanup transaction-specific across crashes. Verify structured FPGA inputs and task summaries against source values. Repeat the blocked software and multistep runs only on a qualified isolated runtime.

All opt-in drivers are under `tests/Phase12*`, outside CTest. Compile `Phase12Qwen.cpp` from `build-dev` using the same MinGW include and link response files as [the personal driver](phase-12-local-qwen.md), replacing the source and output names. Run `ellaPhase12Qwen.exe --live-local-qwen` with one of `research`, `client`, `daily`, `grounded`, `days`, `fpga`, `labeled`, `review` or `recovery`. Use the offscreen Qt platform. FPGA stages require `P12_FPGA_ROOT` pointing at the selected ZCU102 project with the same layout. Use a separate evidence directory or archive existing generated documents before a repeat because outputs are created exclusively. Preserve the two reviewed days artifacts together for the execution replay. Link `Phase12Productivity.cpp` with the `ellaPersonalWorkspaceTests` response files and run the resulting program with `--validate-local-productivity`. See the Python file headers for the restore and execution commands.
