# LocalForge V0.1 release report — draft

**Decision: release gate open.** V26 adds Linux benchmark prerequisite/operational adapters and request-bound container startup measurements to the approved Ubuntu VM/rootless Docker executor. Full regression passes 1,045 tests with one known symlink privilege skip; all 108 packaged modules match source. [Linux evidence and limits](setup-linux-executor.md) are distinct from historical Windows qualification and its Application Control blocker. Fresh representative acceptance and the full comparable matrix remain separate gates. The historical v21 expense trial integrated one of five tasks. See the [approved definition of done](localforge-approved-plan.md#26-v01-definition-of-done), [Linux amendment](localforge-linux-execution-amendment.md) and [benchmark gate](benchmarks.md).

The [v26 local Linux diagnostic](m11-v26-linux-diagnostic.md) completed with one
of five expense tasks integrated and acceptance false. Linux operational gates
and measurement coverage pass; implementation/repair quality remains a blocker.
There were no supervisor/cloud calls. This single diagnostic does not complete
the representative suite or comparison matrix.

The [2026-10-24 audit](m11-stall-audit.md) identified a missing native preflight and
unpopulated per-trial lifecycle fields that made the previous automatic gate
unreachable. V21 regression and operational qualification pass. The unchanged guest runner now
passes a fixed native probe; the prior certificate blocker is historical.

## Pinned assets and source

| Asset | Recorded identity | Evidence |
| --- | --- | --- |
| Approved architecture | SHA-256 `a45e8ffb31131b0f12606a233cecc54937e5c647011c96a0217896defb78e302` | [M11 checkpoint](../logs/m11-checkpoint-2026-10-23.json) |
| Last fully regressed implementation | SHA-256 `f4927e84ff21fdca1e2d80eb7c2a308c19442b52a2f968ecf8c1281a80589053` (v24; native qualification blocked); **not a final release pin** | [v24 model-free validation](../logs/m11-v24-model-free-validation-20261025.json) |
| Local model | Qwen2.5-Coder-7B-Instruct Q4_K_M, SHA-256 `509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c` | [M8 qualification](models.md) |
| Model server source | llama.cpp commit `5f436dddb440a288ee5611d7d1eca564a6aca9f4` | [M8 qualification](models.md) |
| Base Sandbox runtime | SHA-256 `612143e25609f9146ff3c2c66657877ecea19e4cad451624138aaa89ec377d09` | [FastAPI qualification record](../logs/m11-fastapi-qualification.json) |
| Optional FastAPI Sandbox runtime | SHA-256 `d46798fee5699755a7b5c708254651827e3ce2f7b8502e4ab2f703e752affb58` | [FastAPI qualification record](../logs/m11-fastapi-qualification.json) |
| Development wheel | `0.1.0.dev0`, SHA-256 `8734445cfeaf81e5426009e97f4a6e3d07419cb629cc4327ff145d9ec66c8de0` | [v24 wheel inspection](../logs/m11-v24-wheel-inspection-20261025.log) |

These hashes identify the evidence above. A source edit requires a fresh regression, wheel and live comparison pin before final release approval.

## Qualification collected

- [V24 model-free validation](../logs/m11-v24-model-free-validation-20261025.json) records 971 passes and one known symlink privilege skip in 475.71 seconds, 101 focused passes, scoped lint/compilation and offline package/isolated inspection. All 99 packaged Python modules match source. The two-call replay reproduces the old duplicate-ID failure and passes with the bound schema. Native qualification remains blocked by Application Control; [evidence](m11-v24-completion-checks.md) retains the failed roots and read-only diagnostics. No current-pin quality repetition has started.
- [V23 qualification](../logs/m11-v23-qualification-20261025.json) records 961 passes and one known Windows symlink privilege skip in 482.88 seconds, 122 focused and 19 final import-presence passes, scoped lint/compilation, offline wheel/isolated inspection, and all 99 packaged Python modules equal to source. Native lifecycle probes pass for both pinned images, followed by 61 conductor control/recovery tests. The [import-presence repair](m11-v23-import-presence.md) addresses one retained worker failure path; fresh representative quality acceptance is still required.
- [V22 qualification](../logs/m11-v22-qualification-20261025.json) records 950 passed and one known Windows symlink privilege skip in 469.16 seconds; the 83-test focused suite, scoped lint/compilation and isolated wheel inspection pass. All 99 packaged Python modules match source. Native preflight, cancellation and recovered ownership checks passed for both pinned images, plus 61 conductor control/recovery tests. No v22 quality-model trial has started.
- [V21 qualification](../logs/m11-v21-qualification-20261025.json) records 945 passed and one known Windows symlink privilege skip in 519.37 seconds. Scoped lint/compilation and isolated wheel inspection passed; all 99 packaged Python modules match current source. Both pinned images passed native cancellation and recovered ownership checks, plus 61 conductor control/recovery regression tests. The operational evidence is validated from raw artifacts and source/settings identities. Original exec handles expired before collection; retained complete logs and JUnit establish completion, with process exit codes unavailable.
- [M8 hardware qualification](models.md) measured one-slot prompt throughput at 3218.10 ± 36.68 tokens/s for 512 tokens and 3153.40 ± 16.68 tokens/s for 2048 tokens, and generation at 71.96 ± 0.55 and 72.55 ± 0.12 tokens/s respectively. Thirty protected end-to-end tasks passed. The qualified setting is one decoding slot with 4096 context tokens per slot. Two slots remain unpromoted.
- [FastAPI runtime qualification](../logs/m11-fastapi-qualification.json) passed its guest API and isolation checks, resource checks and eight tamper-rejection probes for the separately selected offline image.
- [v12 regression](../logs/m11-regression-v12.log) recorded 874 passed and one known Windows symlink privilege skip. Scoped Ruff, compilation, offline development-wheel build and wheel inspection passed for this source pin. The protected benchmark contracts were refrozen with Ruff-only import sorting in v11; all three baseline seed trees pass the trial lint check. Their canonical task IDs and manifest hashes changed before any accepted live repetition. The [security record](security.md) describes the trust boundaries and remaining security gates.
- [v13 regression](../logs/m11-regression-v13.log) recorded 878 passed and one known Windows symlink privilege skip. Scoped Ruff and compilation passed. The offline v13 wheel built and passed package inspection. The Sandbox adapter now rejects a nonzero guest exit before any export attempt, and worker checks that cannot run are recorded as environment failures rather than implementation repairs.
- [v15 regression](../logs/m11-regression-v15-20261018.log) recorded 887 passed and one known Windows symlink skip. The 336-test focused suite, asyncio debug cancellation checks, scoped lint/compilation and isolated wheel inspection passed. A [real threaded replay](../logs/m11-threaded-probe-v15-20261018.log) passed all four checks using one token across worker and trial loops and stopped its Sandbox. The protected fixture import classification is now fixed before source modules appear; [all 33 contract ASTs are unchanged](../logs/m11-fixture-refreeze-20261018.json).
- [v16 regression](../logs/m11-regression-v16-20261018.log) recorded 890 passed and the one known symlink skip. The exhausted-retry preparation loop now settles the task as blocked, and a no-ready job pauses its project before completing its receipt. [Combined quiescence tests](../logs/m11-v16-quiescence-20261018.log) prove bounded preparation and no additional attempt. The offline wheel passed isolated inspection; [qualification hashes](../logs/m11-v16-qualification-20261018.json) identify this source.
- [v17 regression](../logs/m11-regression-v17-20261018.log) recorded 902 passed and the one known symlink skip in 412.50 seconds. Cumulative repair now retains immutable candidate/checkpoint code, including partial worker failures, failures before editing and interruptions. Tests cover original-base flattening after tip advancement, mutable-worker tampering, protected scope, stale claims and restart lineage. Scoped lint/compilation and isolated wheel inspection pass; [qualification hashes](../logs/m11-v17-qualification-20261018.json) identify the source and package.
- [v18 regression](../logs/m11-regression-v18-20261018.log) recorded 910 passed and the one known symlink skip in 409.60 seconds; 74 focused worker/conductor cases passed. Completion IDs and length are bound to approved checks, with independent worker validation, and repairs inspect inherited changed Python code. Scoped lint/compile and isolated wheel inspection pass; all 96 packaged Python modules match the workspace bytes. [Qualification hashes](../logs/m11-v18-qualification-20261018.json) identify the new source and package; prior live results retain their original pins.

## Live benchmark and release status

The v21 source passed 945 tests with one known symlink skip in 519.37 seconds,
plus both-image native operational qualification. Its one-worker, reviewer-enabled,
cloud-disabled expense trial at `build/m21live1` completed with acceptance false:
export integrated, amounts/storage/summary blocked, CLI pending. Ten attempts,
62 local responses and 13 project verification invocations were measured; all13
project guests plus the preflight guest stopped, and the model exited.
[Sealed evidence](../logs/m11-v21-live-final-evidence-20261025.json) and the
[diagnosis](m11-v21-expense-diagnosis.md) retain the result and observed causes.

The durable report contains one rejected integration; the original v21 metric
incorrectly records zero integration failures. V22 fixes the counter to use the
actual rejected state. A [historical reanalysis](../logs/m11-v21-metrics-reanalysis-v22-20261025.json)
returns one failure without changing the original trial or claiming a new live
measurement. [The current checkpoint](../logs/m11-checkpoint-2026-10-25.json)
records the correction and renewed qualification. No v22 live result is claimed.

The preceding model-free source was v20: 927 passed and one known symlink skip in
442.61 seconds, plus 51 focused passes. Scoped lint/compile, offline wheel and
isolated inspection pass; all 97 packaged Python modules match source. V19 added
trusted syntax/lint selection and source-bound historical repair diagnostics;
v20 holds shared Sandbox admission across threaded integration verification.
The v20 source has no live result.

The latest [v19 native trial](../logs/m11-v19-live-final-evidence-20261023.json)
completed in 573.98 seconds with acceptance false: zero tasks integrated, four
blocked and one pending. Model admission passed; five guest invocations failed
before verification and all stopped. A separate fixed-fixture probe established
that Application Control blocked the exact unsigned runner before process start.
The [trust report](m11-guest-trust-blocker.md) records host/guest policy differences,
teardown and the absence of an available signing certificate. Security policy
remains unchanged. Fixed native checks and isolation must be requalified after
an approved trust solution, before a fresh source-pinned live trial. Earlier
successful guest qualification does not establish present executable trust.

The frozen matrix is three projects × one or two logical workers × reviewer off/on × supervisor off/on × three repetitions, for 72 one-slot trials. The v7 through v12 diagnostics produced no accepted repetition. The [v12 diagnostic](../logs/m11-v12-diagnostic.log) timed out after 900 seconds; its [summary](../build/m11-v12/summary.json) records 0 completed, one blocked and 71 pending. Nine guest runner invocations returned exit code 1; their later exporter invocations were blocked by Windows Application Control. All nine Sandbox ownership records are stopped and the final inventory is empty. A model-free [v13 replay](../logs/m11-v13-trial-probe.log) of the exact v11 trial tree that passed earlier now also returns guest exit code 1. The guest failure cause remains unknown. The v13 adapter stops at this first failure, leaving no writable export share. Earlier roots have different source or fixture pins and cannot count toward the current matrix.

On 2026-10-18 the guest startup failure did not recur. A fresh v13 diagnostic
timed out with no integration; its exported trial results exposed the distinct
cancellation-loop error and protected import-formatting defect repaired in v15.
Those roots remain retained. The [v15 repetition](../logs/m11-v15-live-20261018.log)
used one worker, local review and disabled cloud supervision. It was stopped
after retry exhaustion left an unclaimable task pending and the conductor
prepared 303 snapshots for six attempts. All twenty Sandboxes had stopped;
no attempt or integration was active when its owned process tree was stopped.
The [interruption record](../logs/m11-v15-interruption-20261018.json) preserves
the original journal hash and reason. Its summary records zero completed,
one blocked and 71 pending trials. No successful repetition is claimed.

The fresh [v17 startup diagnostic](../logs/m11-v17-live-20261018.log) stopped
before any task claim or Sandbox. A separate readiness probe reproduced the
qualified model's minimum-memory failure: [399 MiB free after loading](../logs/m11-model-readiness-v17b-20261018.log),
below the required 512 MiB. The source and fixtures remain pinned; the memory
gate was retained. Its original root records zero completed, one blocked and
71 pending trials. After the user freed GPU memory, readiness passed with
1949 MiB free after model load and qualified settings unchanged.

The fresh [v17b trial](../logs/m11-v17b-live-final-evidence-20261018.json)
completed in 693.98 seconds with acceptance false. One of five tasks integrated
after worker, conductor and integration verification; three tasks blocked and
one remained pending. Eight attempts and nine prepared snapshots remained
bounded; four repair inputs exactly match prior immutable checkpoints. All six
guest ownership records are stopped, all six verification results were recorded
(four pass, two fail), and the project settled PAUSED. There were no supervisor
calls. The report includes 162 whole-host resource samples and minimum sampled
free VRAM of 1563 MiB, but cancellation/recovery measurements remain null.
The summary records one completed result and 71 pending trials, with the release
gate false. This is partial task progress, not successful project acceptance.

The [v18 trial](../logs/m11-v18-live-final-evidence-20261018.json) completed in
1289.35 seconds with acceptance false: export integrated, three tasks blocked
and one remained pending. Both storage and export produced normal completions
with approved check IDs; storage's completion used 70 tokens. Storage passed
task checks but failed integration Ruff checks. Ten attempts retained ten
worker-input snapshots and two separate verification-workspace snapshots; all
six repair inputs match their checkpoints. All twelve guests stopped and all
twelve verification results were recorded (seven pass, five fail). Native
cleanup found no owned model/guest process or Sandbox.

The v18 run made zero supervisor calls and recorded 273 whole-host resource samples,
with minimum sampled free VRAM of 1638 MiB. A separate generated-code patch hit
its output limit. Cancellation/recovery measurements remain null. The next
engineering work at that pin was trusted lint-check availability and preserving outstanding
source-bound failure diagnostics through non-progress repairs. Required
acceptance checks, protected fixtures and qualified caps remain unchanged.
This result belongs to the v18 pin and cannot be combined with the earlier
source roots as a source-consistent release matrix.

V19 implements those repair changes; their effect on native project acceptance
remains unmeasured because its guest runner could not launch.

| Gate | State | Evidence still required |
| --- | --- | --- |
| Three reproducible live benchmark projects | Open | Complete measured comparisons for all required configurations; at least one configuration with three successful repetitions per project. |
| Source-consistent comparison | Open | Identical final implementation and settings hashes across all counted trials. |
| Metrics coverage | Open | Every required field available, including queue, Sandbox start, output rates, resource peaks, verification time, cancellation and recovery. |
| Cancellation and recovery | Open | Validated source/settings-bound operational qualification: native probes for both images plus conductor cancellation and persistent-state restart regression. |
| Decoding-slot recommendation | One slot retained | Compare throughput and quality under the approved promotion thresholds before qualifying two slots. |
| Final package and security/recovery regression | Open | Final source regression, security and recovery tests, inspected release wheel and hashes. |

No final success rate, autonomy percentage, average cost, throughput comparison or V0.1 release claim can be calculated from the current live matrix. Keep cloud calls disabled for local-capability measurements; exceptional supervisor measurements require their separate opt-in and existing budget controls. Do not repeat the completed M9 live supervisor smoke. Exact commands and the next action are in [progress.md](../progress.md).
