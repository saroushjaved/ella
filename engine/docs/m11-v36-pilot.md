# Prepared M11 recovery pilot

One bounded pilot was authorized on 2026-11-01 with the reply "Allow one bounded
pilot". The exact scope is retained in
`logs/m11-v36-pilot-authorization-20261101.json`. Execution results are separate
journal evidence and must not be inferred from this proposal.

The proposed action is one fresh expense CLI trial using
`docs/linux-executor-guided-pilot.toml`, one worker and decoding slot, local review
enabled and a 900-second trial deadline. It enables the new supervised phase for
that project only, with at most one guided repair per eligible failed task, at
most six subscription-supervisor calls per project, 20,000 input tokens and
3,000 output tokens per call. Existing budget checks remain active. This uses
the Codex subscription adapter and does not select API billing.

Only a bounded, redacted packet of frozen benchmark source, tests, failure and
review evidence may be transmitted. Worker execution remains offline in the
qualified Linux VM. The supervisor cannot edit files, change acceptance, expand
scope or publish. The local worker still must pass all protected checks.

The selected retained Codex executable is version 0.156.1 at
`.tools/codex-0.156.1/package/vendor/x86_64-pc-windows-msvc/bin/codex.exe`, with
SHA256 `70bcb05f9bf1a4e7306edd0cd1b57d02af3267ad02a34b26f45c8c4bb20a3301`.
It matches the existing isolation qualification. The current desktop executable
has a different hash and is not substituted. No M9 live smoke is rerun.

Qualification of this configuration performs fixed dependency probes and mocked
operational tests only. A fresh local baseline uses the same configuration with
`--supervisor disabled`, so the immutable project opt-out prevents cloud calls.
After explicit authorization, the proposed command is:

```powershell
.venv\Scripts\python.exe -m localforge.benchmarks.harness --root build/m36matrix1 --assets-root . --config docs/linux-executor-guided-pilot.toml --project expense_cli --workers 1 --reviewer enabled --supervisor enabled --allow-supervisor-measurements --timeout-seconds 900 --max-trials 1 --operations-evidence build/m36op1/qualification.json
```

Its result must be measured honestly. One passing trial does not establish
reproducibility or complete the approved comparison matrix. Repeated or broader
cloud trials are outside this proposed single-pilot authorization.
