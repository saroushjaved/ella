# V26 Linux benchmark adapter qualification and local diagnostic

The Linux benchmark adapters passed qualification. The first local diagnostic
completed with acceptance false: one of five canonical expense tasks integrated.
M11 and V0.1 release remain open.

## Qualified cohort

- Host implementation: `db6366262cc212ab23332cff4e2f6407b775e6e0f3b365f4e17cbfa437aff1be`.
- Installed wheel: `218b0e39e96f9bc9ace129b6a181be6f93bb3f7f6d4b602923323e4a7f900b58`.
- All 108 packaged Python modules match current source.
- Full regression: 1,045 passed and one known Windows physical-symlink privilege
  skip in 487.18 seconds. Focused adapter/metrics regression: 121 passed.
- Fresh executor qualification: `build/linux-vm/q26-2`; the published
  `build/linux-vm/qualification.json` includes host regression/package evidence.
- Fresh dependency probes for all three projects passed compileall, pytest,
  Ruff and required imports through the ordinary Linux verifier.
- Operational regression: 94 passed in 116.49 seconds. Independent validation
  checks source/settings/VM identity, exact per-project fixture/check descriptors,
  raw request/result/ownership records, cancellation/recovery observations,
  artifact hashes and startup measurements.
- Operational evidence: `build/m26op1/qualification.json`; admission pointer:
  `build/linux-vm/benchmark-qualification.json`.

Operational settings hash:
`dc2277de3f5d1c41ab137f477cb52cea9154fe3f23002a3a1637dbab86706135`.
It includes [Linux configuration](linux-executor.toml), timeout 900 seconds and
the existing inference/runtime limits. A different setting requires matching
operational qualification. The VM, Docker image and model pins were preserved.

## Local quality result

The diagnostic used the same source/settings cohort, one logical worker, one
decoding slot, no reviewer and no supervisor. The root `build/m26diag1` is fresh
and retained; it does not reuse earlier Windows trial results.

| Observation | Result |
| --- | --- |
| Measured trial | Complete; acceptance false |
| Canonical tasks integrated | 1 / 5 (CSV export) |
| Other task states | Amounts, storage and summary blocked; CLI pending |
| Project state | Paused after the job drained |
| Attempts | 10 |
| Local model calls | 42 |
| Local tokens | 91,546 input; 5,471 output |
| Supervisor/cloud calls | 0 |
| Recorded trial wall time | 189.72 seconds |
| Verification failures | 7 |
| Integration failures | 1 |
| Total measured container startup | 1,977 ms |
| Unavailable required measurements | None |
| Owned generated-check runs stopped | 13 / 13 |

The retained check output shows incorrect implementation and unsuccessful local
repair. Amount parsing called methods unavailable on Python floats. Storage
initially passed its functional task check, then failed integration lint; a
later repair returned a different row shape and failed the functional check.
CSV export initially omitted a standard-library import and subsequently repaired
and integrated successfully. These are observed outcomes of this diagnostic,
not evidence of representative project acceptance or a general quality rate.

The harness exits 1 because the release gate remains open; the measured trial
itself completed. Its summary records one completed trial, 71 missing matrix
entries, passing Linux operational qualification and no successful representative
project. No cloud-enabled matrix entry was executed.

## Retained evidence and next step

- [Diagnostic summary](../build/m26diag1/summary.json).
- [Bound report, ownership and event evidence](../logs/m11-v26-expense-diagnostic-evidence-20261026.json).
- [Post-trial audit](../logs/m11-v26-post-trial-audit-20261026.json).
- [Full regression](../logs/m11-v26-final-regression-20261026.xml).
- [Current checkpoint](../logs/m11-checkpoint-2026-10-26.json).

The final audit found no workload containers. The inference server and host
diagnostic processes stopped; the dedicated VM intentionally remains running.
Preserve all failed attempts, protected contracts, source/model/security limits
and historical cohort evidence. Next, inspect general repair-generation failure
frames before more quality trials. Do not insert benchmark implementations into
trusted prompts, relabel failed acceptance, repeat M9 or infer cloud permission.
