# M11 stall audit — 2026-10-24

M11 accumulated real implementation repairs, repeated infrastructure failures,
and two benchmark-workflow defects. Passing unit tests alone could not finish it.

## Confirmed causes

1. **Native readiness was checked too late.** The benchmark preflight checked
   runtime directories, but never launched the runner. The v19 trial spent 574
   seconds and 33 local model responses before finishing with zero integrated
   tasks because the runner could not start. The v21 preflight executes a small
   fixed fixture through the selected pinned image and ordinary verifier before
   creating a benchmark repository, project or model. One native prerequisite
   failure stops the suite; a later explicit retry creates fresh evidence.
2. **The release gate was unreachable through the production measurement path.**
   It required `cancellation_success=True` and `recovery_success=True` in every
   quality trial. Neither field was ever populated. V21 separates operational
   qualification from quality repetitions. A dedicated command exercises native
   cancellation, durable guest ownership and idempotent recovery for both pinned
   images, plus the existing conductor/SQLite/Git cancellation and restart tests.
   The gate validates source/settings identities, raw artifact hashes, required
   regression cases, native CLI traces and stopped ownership records.
3. **Comparison outcomes had been confused with universal success.** The approved
   plan requires measuring acceptance across configurations, not 72 perfect
   outcomes. V21 reports complete comparable measurements separately. Release
   still requires the full source-consistent matrix, operational qualification,
   and at least one configuration with three successful repetitions for each
   representative project. Failed comparison outcomes remain visible and immutable.

The earlier tests constructed successful cancellation/recovery booleans directly;
they therefore did not expose the missing production measurement path. New tests
cover absence/tampering of operational evidence and unsuccessful comparison cells.

## Native blocker changed

The 2026-10-23 launch refusal is retained in
[the original report](m11-guest-trust-blocker.md). On 2026-10-24 a fresh fixed-fixture
probe launched the exact same unsigned runner and passed compileall, pytest and
Ruff. Its guest reports SAC value 2 (evaluation), whereas the previous guest
reported value 1 (enforcement). Code Integrity activation events name an evaluation
policy; no launch error was observed. No host or guest security setting was changed
by this work. The cause of the environmental change has not been established.

Evidence: [native probe](../logs/m11-guest-ci-events-20261024.log).
The earlier account-limit interruption occurred before the diagnostic process
started; the normal approval path later allowed it to run.

An available certificate is therefore not a current prerequisite. Native launch
trust can change independently of source, which is why each new trial now probes
it again. The fixed probe alone does not claim full project acceptance or release.

## Execution order

1. Finish the v21 regression, package inspection and operational qualification.
2. Retain the resulting source/settings/assets and all earlier unsuccessful roots.
3. Run a fresh one-worker, reviewer-enabled, cloud-disabled expense trial.
4. Diagnose any project-level failure from that trial before expanding the matrix.
5. Complete the comparisons and release report only after the evidence supports it.

Operational qualification is produced with a fresh short workspace path:

```powershell
.venv/Scripts/python.exe scripts/qualify_m11_operations.py --root build/m21op1 --assets-root .
```

Pass its `qualification.json` to the benchmark with `--operations-evidence`.
It must match the benchmark's implementation/settings hashes. The command makes
no model or cloud calls. Missing, simulated, stale, incomplete or changed evidence
keeps the release gate closed. Native guest teardown uses existing ownership
checks; generated code continues to execute only in Windows Sandbox.
