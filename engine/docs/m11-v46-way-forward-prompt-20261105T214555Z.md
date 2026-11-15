# Continue M46 after the measured URL failure

You are working in `D:\003-Work\007-Agentic_Handler` on Windows/PowerShell.
Implement one bounded correction to worker failure accounting, validate it
offline, and prepare a concrete evaluation plan for the unresolved model
repair problem. Finish by updating the handoff and progress log, then stop.
Live qualification and inference are subsequent assignments.

The completed investigation establishes that the candidate repeatedly failed
to turn a known dependency mismatch into a working change within its write
scope. It also establishes that durable accounting loses the specific worker
stop reason. Improving that accounting makes later results interpretable.
Its effect on model repair quality needs measurement.

1. Read the current handoff at the top of `implementation.md` and the final
   entries in `progress.md`, then read the following files in order.

   - `docs/m11-v46-url2-diagnosis-20261105T213900Z.md`
   - `logs/m11-v46-forward-audit-20261105T214555Z.json` and its `.run.json`
   - `logs/m11-v46-url2-trace-results-20261105T213805Z.json`
   - `logs/test_m46_failure_accounting_20261105T213650Z.py` and
     `logs/m11-v46-accounting-probe-20261105T213746Z.stdout.txt`
   - `docs/m11-v46-review-path-contract.md` and
     `docs/m11-v45-repair-guidance.md`
   - `docs/localforge-linux-execution-amendment.md` and the M11 section of
     `docs/localforge-approved-plan.md`

   Inspect `git status --short`. Much of this repository is untracked.
   Preserve existing work and historical evidence. Use
   `.venv\Scripts\python.exe -B`. Use fresh UTC-stamped filenames and reject
   existing output paths before opening logs, reports or test roots. Read
   historical runners and verifiers as references. Several have fixed paths.
   The investigation verifier
   `logs/m11-v46-url2-verify-20261105T213328Z.py` takes an explicit output path
   and opens it exclusively, so it can be used with a fresh output filename.

   Establish the starting source with `implementation_hash()`. Its expected
   value is `fc1e3d62c727e2d375abacdbc9ed530db7be8aad3d3cc192660ddab349cda851`.
   Verify the latest outcome and its 340 artifact references before relying on
   them. The expected outcome SHA-256 is
   `1caf5305e0df3bb488f8727ce4cd32e444297a5f96c5a3a8b6612430e0870294` at
   `logs/m11-v46-url2-20261105T202601Z/outcome.json`.
   Its sibling `state.sqlite3` has SHA-256
   `1cc36b8823693a687d5fb18a1f2020743b54d9283c0e919222f5794c2b305987`.
   Open it using a resolved URI with `mode=ro&immutable=1` and check integrity.
   Resolve any expected/observed identity difference before implementation.

2. Carry forward the measured result and the distinction between the failures.

   | Attempt | Observed failure and termination | Subsequent result |
   | --- | --- | --- |
   | Database initial, `6ca9ead7-87d8-461b-a935-4c9328e0bf9a` | Its last protected check reported `no such table: links`. Three identical successful reads of `tests/test_baseline.py` at turns 11, 12 and 13 triggered the repeated-observation guard. | Database passed on local repair and integrated. |
   | Repository initial, `1507779a-781f-4c33-857b-26694b76653b` | The check failed to import `codes`. The worker fixed that import, retained an unavailable dependency call, then submitted three identical unchanged patches. The repeated-failed-tool guard ended turn 14. | Local repair inherited the changed source and the earlier, source-tagged check evidence. |
   | Repository local repair, `66810330-d82d-4b58-b6b6-4fb6406852a3` | The check reached `codes.decode()` and failed with `AttributeError`. Three identical rejected patches ended turn 8. | Review repair inherited the same implementation and received the new check evidence. |
   | Repository review repair, `9f7ab4b7-6800-4650-8b42-2de4c9f7200a` | The admitted reviewer named the writable caller and missing symbol. Its finding reached the worker intact. The only accepted edit removed one trailing LF. Three identical rejected patches ended turn 8. | This attempt ran no check. Repository exhausted ordinary repair and became blocked. |

   All four records persist `detail=WorkerLimitError` and fingerprint
   `acbbce1fe969082dcc145693c1c9f7b14a6085e09caeac7a33b0960d31332a2c`.
   The run therefore supplies examples of two different guard branches being
   collapsed into the same durable value. The scripted runtime probe reproduces
   that loss on a generic task and fails its distinct-fingerprint assertion.

   The reviewer reasoning field has exactly 512 characters, which matches its
   schema maximum. The response has `finish_reason=stop`. Its finding lacks a
   concrete correction. The full reviewer reasoning is retained in the audit
   but omitted from the `ReviewResult` projection. The selected finding and
   writable target survive feedback extraction and context admission. These
   facts do not establish that more output tokens or forwarding the reasoning
   would produce a valid repair.

   The current prompts already require caller-local correction using available
   dependency APIs. `reviewer-v3` explicitly permits a helper in the writable
   module. Admission validates structure and scope. It cannot establish the
   semantic adequacy of a natural-language recommendation. The repeated patch
   rejection and attempt settlement follow the configured contracts.

   `build/m46u2` is complete at stage `reported` with measured failed acceptance,
   six integrated tasks, one blocked task and three pending tasks. Ten attempts
   ended, six passed and four failed. All 95 worker and one reviewer reservations
   returned usage. Project time was 1,763.313771 seconds, with zero cloud calls,
   human rescues, integration failures or unavailable measurements. The paused
   project has no active attempt. The final recorded cleanup stopped 44/44
   ownership records and observed zero containers and owned Windows processes.
   The earlier `build/m46url1` interruption has no acceptance measurement.

3. Implement the narrow accounting repair through normal worker settlement.

   Use `src/localforge/errors.py`, `src/localforge/agents/worker.py` and
   `src/localforge/conductor/service.py`. Reuse the existing coordinator and
   feedback serialization in `operations.py` and `feedback.py`.

   Give `WorkerLimitError` an optional internal, allowlisted reason for
   `repeated_failed_tool` and `repeated_observation`. Preserve existing
   message-only construction and exception inheritance. Attach the reason at
   the two existing worker guard branches. Derive a stable bounded detail such
   as `WorkerLimitError:repeated_failed_tool` when the reason is present, and
   pass exactly that detail to both durable settlement and failure feedback.
   Use the existing class-name fallback for untagged limits and other errors,
   including `WorkerOutputLimitError`. Reject unsupported reason values.
   Keep free-form exception messages, paths, tool arguments and model-generated
   content out of the persisted reason. The existing detail field can represent
   this change without a SQLite migration or new persisted domain fields.

   Preserve the guard predicates, counters, thresholds, failure classes,
   retries and checkpoint lineage. Keep check evidence and its original source
   identity when it is available. Legacy records must retain their recorded
   hashes and remain readable. Reason codes identify termination branches.
   They make no claim that every failure within a branch has the same code defect.

   Audit the downstream use of failure fingerprints in
   `conductor/escalation.py`. Distinct new reasons may satisfy an existing test
   for distinct failures under an explicitly enabled supervisor policy. Cover
   that behavior and the existing authorization gates. Preserve the current
   disabled supervisor policy and zero cloud calls.

4. Retain a failing regression, implement the repair, then validate it.

   Adapt the generic probe into `tests/m11/test_worker_failure_accounting.py`.
   Run it against the starting source and retain the expected failure first.
   Exercise `ProjectRuntime` and the conductor's `prepare`/`run_one` entry
   points with scripted providers and fake execution. Cover both repetition
   branches, distinct reasons and fingerprints, stable repeated reasons, exact
   agreement between database and feedback records, and the reason arriving in
   the following worker's bounded input. Assert the original response counts
   and task transitions. Add compatibility coverage for old feedback, untagged
   limits and output-limit errors. Preserve existing privacy and source-binding
   checks.

   Run the new regression green, the following focused suites, then the full
   suite. Record every command, cwd, duration, exit code, stdout/stderr and XML
   path. The retained 93-test pass is evidence for the starting implementation.

   ```powershell
   .venv\Scripts\python.exe -B -m pytest -q tests/m11/test_worker_failure_accounting.py
   .venv\Scripts\python.exe -B -m pytest -q tests/m5/test_worker.py tests/m11/test_worker_finish.py tests/m11/test_worker_failure_accounting.py tests/m11/test_retry_exhaustion.py tests/m11/test_repair_context.py tests/m11/test_repair_source_context.py tests/m11/test_actionable_repair.py tests/m11/test_review_path_contract.py tests/m10/test_token_limits.py tests/m10/test_operational_escalation.py
   .venv\Scripts\python.exe -B -m pytest -q
   ```

   Add fresh `--basetemp` and `--junitxml` paths to each command and use a
   recorder that opens its output files exclusively. Treat a Windows file
   permission failure as a setup problem and preserve its evidence before a
   fresh permitted rerun. If a new general implementation defect emerges,
   isolate it with a deterministic reproduction and report it before broadening
   this repair.

5. Write a preregistered evaluation plan for the unresolved repair behavior.

   Specify one future synthetic project with four independent, disjoint caller
   tasks and supplied read-only dependencies. Two tasks should require choosing
   an available API in place of an unavailable call. Two should require adapting
   available primitives within the writable caller. Define each task's contract,
   dependency API, starting source, write scope, protected checks and success
   criteria before inference. Use domains independent of URL shortening, base-62
   conversion and SQL storage. Keep the canonical benchmark fixtures sealed.

   The hypothesis is that the candidate can perform generic caller-local repair
   when the dependency contract and desired behavior fit comfortably within the
   normal context budget. Run through the ordinary conductor, worker, reviewer,
   broker, checks and integration path. Keep the candidate model, prompts,
   schemas, sampling and resource limits pinned. This design measures baseline
   capability under the actual runtime. A successful test establishes feasibility
   on these cases. It does not isolate a model-versus-orchestration cause or
   estimate reliability from four outcomes.

   Specify how a future runner will capture the exact bounded requests, action
   schemas, responses, tool results, check artifacts, source hashes and final
   integration outcomes in fresh private logs. Trace recording must preserve the
   normal requests and decisions. Use scripted providers to validate any future
   recorder before relying on its live evidence. Derive call and deadline limits
   from the existing policy, including the reviewer reservation, and account for
   every completion. Score all four tasks, including those left pending or
   blocked. A changed hash or a reviewer saying "repair" is insufficient for a
   pass. Require successful trusted checks and integration with read-only
   dependencies and protected checks intact.

   Predeclare the interpretation. Four integrated cases support one separately
   assigned fresh URL diagnostic. Failure on the direct API cases motivates
   investigating basic caller selection and action generation. Success on those
   cases with failure on the adaptation cases motivates a focused test of repair
   reasoning. Exact actionable review followed by ineffective patches directs
   attention to the worker. A symptom-only review directs attention to reviewer
   output quality. Preserve all outcomes and avoid extending limits, adding
   hints or repeating failed cases within the same evaluation. Any later variant
   needs its own stated hypothesis and a fresh result.

   The deliverable here is the evaluation specification and qualification/run
   checklist. Generated code and protected checks from a future live evaluation
   must execute through the qualified Linux executor. Fresh source snapshot,
   wheel inspection, native qualification, operational qualification and an idle
   readiness audit are required for the changed implementation before inference.

6. Preserve the execution policy and finish the handoff.

   Keep the three-attempt policy, 32-turn ceiling, 512-call project cap,
   7,200-second deadline, one worker/inference/sandbox slot, local reviewer,
   zero supervisor/cloud calls, worker-v16/reviewer-v3 and the
   8192/5888/2048/256 context/input/output/safety limits. Keep model files,
   prompts, action schemas, benchmark fixtures, generated applications,
   dependency images and security policy intact during this offline assignment.

   Deliver the minimal production diff, retained red and green validation,
   the synthetic evaluation specification, and an updated current handoff with
   an appended progress entry. Record the new source identity and recheck the
   historical seals. Preserve checkpoint bytes under a fresh name if replacing
   a checkpoint. Historical qualification belongs to its recorded source.
   State the remaining model-quality uncertainty and the exact next authorized
   action. M11 remains `in_progress`, release gate false, profile promotion and
   the eligible nine-trial cohort unverified. Stop after these deliverables.
