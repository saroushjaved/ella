# Complete verification timing for bounded reports

M39's live expense run exposed the need to finish real model acceptance. While
it continued unchanged, a separate reporting reproduction confirmed a release
measurement defect: the benchmark summed public report details. Reports omit
old details to fit their response bounds, so larger projects lost their complete
verification time even when all timings remained in durable state.

The explicitly simulated database at `build/m39-report-cap-probe` contains134
verification runs. Its bounded report retains100, omits34 and exports a null
verification duration. This reproduction is not model qualification evidence.

The M40 candidate sums complete project-scoped timings from durable SQL runs and
runtime verification events. SQL takes precedence when both describe one run;
identical event duplicates count once and conflicting measurements stay
unavailable. Missing, invalid, empty or overflowing timing data remains unknown.
The live benchmark supplies this aggregate explicitly, including an explicit
unknown result, so omitted public details cannot silently replace it. Public
report bounds and contents are unchanged.

Only `benchmarks/telemetry.py` and `benchmarks/harness.py` change. No worker,
model, context, attempt, scope, verification or isolation policy changes. The
candidate source is prepared separately at `build/m40-measurement-source`, SHA
`e87c373cb1c711dd241a1d9771cf80ae5777bd7330b690ef850fa9757a3598bf`.
The active M39 expense run stays at its original source. Later trials are held
at native qualification until that run closes and the candidate is qualified.

Fourteen new regressions exercise a genuinely bounded large report, exact
SQL/event de-duplication, project scoping, zero duration, unavailable measurements
and malformed/overflowing values. The isolated focused run passed67 tests in
12.37s. Full isolated regression passed1,210 tests with one known Windows symlink
privilege skip (710.64s while the expense pilot also ran). All111 wheel modules
match those tested bytes and production source. Fresh q40-1 Linux isolation,
resource/output bounds, tamper, cancellation and recovery probes passed. All94 source/settings-bound operational checks also passed (115.72s). These results
do not promote the local model or complete the release.
