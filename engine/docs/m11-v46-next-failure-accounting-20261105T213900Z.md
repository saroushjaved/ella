# Next assignment â€” preserve worker repetition stop reasons

Implement and validate one offline change. Use the [M46 diagnosis](m11-v46-url2-diagnosis-20261105T213900Z.md) and the [red probe](../logs/test_m46_failure_accounting_20261105T213650Z.py). The URL run showed ineffective model edits. This assignment fixes the independently reproduced loss of termination detail.

1. In `src/localforge/errors.py`, let `WorkerLimitError` carry an optional internal enum for `repeated_failed_tool` and `repeated_observation`. Preserve the existing exception messages, inheritance and message-only construction. In `src/localforge/agents/worker.py`, attach the appropriate reason at the two existing repetition branches. Keep each predicate, fingerprint key and limit intact.
2. In the worker exception settlement in `src/localforge/conductor/service.py`, use a stable allowlisted detail such as `WorkerLimitError:repeated_failed_tool` or `WorkerLimitError:repeated_observation` when a reason exists. Keep the current class-name fallback for untagged limits, `WorkerOutputLimitError` and other exceptions. Pass the same detail through the existing coordinator and feedback writer. Persist no free-form exception message, tool arguments, generated content or path. The existing feedback schema and detail-derived fingerprints already support these values.
3. Add `tests/m11/test_worker_failure_accounting.py` from the synthetic runtime probe. Run it against unchanged source first and preserve the distinct-fingerprint failure. Verify the two new detail values, distinct durable fingerprints, the corresponding record hashes, and delivery of the tagged prior detail to the next attempt. Add coverage for stable fingerprints across identical reasons and for old records and untagged limits retaining the existing behavior. Check that stop counts, failure class, check evidence, frozen input lineage and ordinary retry settlement are preserved. The supervisor eligibility code consumes distinct fingerprints when separately enabled. Verify its existing gates and zero calls under the disabled policy. Distinct new reason codes may count separately under the existing enabled-policy test for distinct failures.

Run from the workspace root with a new UTC stamp and absent temp/log paths for every invocation. Record the command, working directory, duration, exit status and separate stdout/stderr. Run the new test red and green with separate roots. Then run focused and full regressions.

```powershell
$stamp = [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffZ')
.venv\Scripts\python.exe -B -m pytest -q tests/m11/test_worker_failure_accounting.py --basetemp=".test-tmp-stop-$stamp" --junitxml="logs/stop-$stamp.xml"

$stamp = [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffZ')
.venv\Scripts\python.exe -B -m pytest -q tests/m5/test_worker.py tests/m11/test_worker_finish.py tests/m11/test_worker_failure_accounting.py tests/m11/test_retry_exhaustion.py tests/m11/test_repair_context.py tests/m11/test_repair_source_context.py tests/m11/test_actionable_repair.py tests/m11/test_review_path_contract.py tests/m10/test_token_limits.py tests/m10/test_operational_escalation.py --basetemp=".test-tmp-stop-$stamp" --junitxml="logs/stop-$stamp.xml"

$stamp = [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffZ')
.venv\Scripts\python.exe -B -m pytest -q --basetemp=".test-tmp-stop-$stamp" --junitxml="logs/stop-$stamp.xml"
```

Preserve SQLite and feedback schema compatibility, existing checkpoints, evidence, quotas, action admission and security boundaries. Keep the three-attempt policy, 32-turn ceiling, 512 calls, 7,200-second absolute deadline, one worker/inference/sandbox slot, local reviewer, zero supervisor/cloud calls, worker-v16/reviewer-v3 and 8192/5888/2048/256 context/input/output/safety limits. Keep benchmark prompts, fixtures, protected checks, dependency images and generated answers intact.

Stop after offline implementation, validation and handoff. Any later authorized inference requires a fresh source snapshot and hash, inspected offline wheel tied to the snapshot, pinned Linux install with native isolation/recovery qualification, source/settings-bound operational qualification and a fresh idle readiness audit. The historical qualification controller documents stage ordering and has fixed output paths. Use fresh tooling and paths for the new qualification. A separate assignment must authorize a live run and reserve a fresh short root. M11 stays `in_progress` with release gate false and promotion unverified.

