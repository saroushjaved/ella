# LocalForge documentation

Start with the [current handoff](../implementation.md) and
[resumable progress](../progress.md). M11 remains in progress; the latest
qualified cohort is V31, with representative acceptance still open.

## Current work

- [V31 profile finish](m11-v31-profile-finish.md) and
  [diagnostic](m11-v31-linux-diagnostic.md): checks precede finish; 2/5 integrated,
  stale read-file preimages and amount degeneration remain.

- [V30 fixes](m11-v30-decision-order.md) and [diagnostic](m11-v30-linux-diagnostic.md):
  reducer lifetime/schema generation order fixed; 2/5 integrated, acceptance open.

- [Current checkpoint](../logs/m11-checkpoint-2026-10-26.json): exact source,
  wheel, settings, identity, validation and artifact hashes.
- [V28 worker finish](m11-v28-worker-finish.md): the validated completion step.
- [V28 diagnostic](m11-v28-linux-diagnostic.md): 2/5 tasks integrated; remaining
  amount-parsing and storage blockers.
- [V29 feedback](m11-v29-existing-target-feedback.md) and
  [V29 diagnostic](m11-v29-linux-diagnostic.md): qualified feedback change;
  1/5 integrated, repeated failed actions and a pending reducer-task warning.
- [Benchmark protocol](benchmarks.md) and [draft release report](release-v0.1.md).
  The release report contains historical cohorts; use the checkpoint for current
  pins and the diagnostic for the latest individual trial.

## Architecture and operation

- [Approved plan](localforge-approved-plan.md)
- [Approved Linux execution amendment](localforge-linux-execution-amendment.md)
- [Linux executor setup](setup-linux-executor.md) and [configuration](linux-executor.toml)
- [Operations](operations.md), [security](security.md) and [model qualification](models.md)
- [Windows setup](setup-windows.md) and [historical Sandbox testing](m6-sandbox-testing.md)

## Retained history

[Documentation archives](history/README.md) preserve the original handoff and
progress byte streams through V28 with SHA-256 records. Benchmark roots, raw
logs, qualified assets and all prior trial evidence remain at their original
paths.
