# M42 URL shortener qualification failure

On 2026-11-01 the sealed M42 cohort stopped after its second clean project.
Expense CLI passed 5/5 in six attempts. URL shortener integrated 6/10 in ten
attempts, with 126 local calls, sixteen verification failures, no integration
failures, complete measurements and zero cloud calls. This is one successful
project out of the nine required qualification projects. Promotion and release
remain unqualified; no comparisons started.

Only the repository task exhausted repair. Its three attempts failed as
implementation failures. Service, API and security remained pending without
attempts. All three retained repository verification outputs report the same
AttributeError: the generated repository calls codes.decode, while the existing
codes module provides encode only. Later retained worker exchanges repeatedly
submit identical repository content. The broker correctly rejects these patches
with: "The patch leaves file contents unchanged. Inspect the current file and
submit a changed replacement." The last attempt incorrectly describes that
rejection as a hash mismatch. No truncation or malformed response was measured.
The evidence establishes a model repair failure, not an unused-retry defect or
proof that broker feedback was absent. Do not modify protected tasks or inject a
benchmark implementation to obtain acceptance.

Retained evidence:

- Original trial: build/m42candidate1/url_shortener/w1-s1-r1-a0/r001/record.json.
- Diagnosis: logs/m11-v42-url-failure-diagnosis-20261101.json, SHA256
  b2f3212d26f5572ac27c2ab319bbe03cc356ac82d7e0c40ef97b5f62279f4853.
- Consistent SQLite backup: logs/m11-v42-url-failed-state-20261101.sqlite3,
  SHA256 89b170e9787e2ecf217e66d8e4a95b8af0107f7da2fd020767ccead27779ebdd.
- Original source, snapshots, tests, qualification note and launchers unchanged.

The recorded worker PID41148, finalizer PID41724 and comparison PID30500 were
absent at inspection. No llama process was found through Get-Process. The finalizer
recorded not_qualified and the comparison controller recorded stopped at
2026-11-01T13:44:40Z. Win32_Process inventory was denied, so a complete command-line
process inventory is unavailable.

Both sandboxed and elevated read-only Linux audits exited1 at the pinned SSH
management health call. No cleanup success is inferred. Elevated Get-VM for the
approved identity also exited1: the Windows account lacks Hyper-V permission.
No VM, network, model, quota or source setting was changed.

Next: restore administrator access to the identity-bound executor and verify
health and empty-container inventory. Then assess a general repair improvement
against this evidence in a new source cohort. Any change needs focused regression,
full/package/native/operational qualification before a fresh bounded trial. Do
not resume the failed root, reset retries, promote the model, or make cloud calls.
