# M6 Windows Sandbox build and live qualification

M6 passed the real Windows Sandbox smoke and security suite on 2026-09-23.
The fake backend tests and a successful .NET publish alone do not qualify isolation.
Never run generated project checks on the host as a fallback.

## Prerequisites

1. Windows Sandbox optional feature enabled; restart Windows if the feature
   installation requests it. On Windows 11 24H2+, install or update the newer
   Sandbox app that includes `wsb.exe`. Confirm the CLI is present in System32
   or the current user's WindowsApps app alias, and run `wsb --help` and
   `wsb list --raw`.
2. Workspace-local .NET SDK 8 is currently at `.tools\dotnet\dotnet.exe`.
   The downloaded official installer is `scripts\dotnet-install.ps1`; its
   recorded SHA-256 is in `progress.md`. The SDK and published output are
   ignored by Git.
3. Build the hash-pinned offline runtime from the workspace's pinned CPython
   and locked pytest packages using `scripts/build_m6_runtime.py`. The script
   also requires the Ruff 0.16.8 x64 archive at
   `.cache/downloads/ruff-0.16.8-x64.zip` and checks its published SHA-256
   before extracting the single executable. The resulting runtime contains
   `python/python.exe` and `ruff/ruff.exe`. Keep it under its dedicated local
   root; do not stage host credentials.

## Build and fake validation

```powershell
& .\scripts\build_guest_runner.ps1
& .\.venv\Scripts\python.exe scripts\build_m6_runtime.py
& .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\m6
```

Pass the exact SHA-256 from `build\guest-runner\runner.sha256` as the verifier's
`expected_runner_sha256`. The verifier stages two identical, hash-pinned copies
of the trusted executable as `runner.exe` and `exporter.exe` in read-only input.
The host output is not mapped during generated-code execution. Once all check
jobs have stopped, the host shares the output and invokes `exporter.exe` to
copy a sealed, hash-bound guest result into the single-file mailbox.

For the repeatable live smoke, use the builder's runtime root and sibling
manifest. Then run:

```powershell
& .\.venv\Scripts\python.exe scripts\m6_live_smoke.py --runtime-root build\m6-runtime
```

The default smoke runs `compileall`, `pytest`, and `ruff`. The script checks the
runtime's observed inventory against `build/m6-runtime-manifest.json`, creates
a temporary Git fixture and exports only its two source
  files to a Git-free snapshot. It invokes `Verifier` and `WindowsSandbox`; it
never executes the fixture on the host. The resulting JSON names each command's
status and content-addressed output artifacts. The script fails before staging
if the Sandbox CLI, runtime inventory, or runner hash is unavailable.

Use `--security --check compileall --check pytest` for the guest isolation
fixture that probes host-path visibility, mapped-input write denial, mailbox
write denial, and outbound networking.

Use `--resource` for the bounded memory, process, CPU-load, timeout, and output
cap probe. Use `scripts/run_m6_tamper_suite.ps1` to repeat the isolated tamper
cases; the per-case outcomes are in `logs/m6-live-tamper.ndjson`.

## Live qualification checklist

Use a fresh, non-sensitive sample repository snapshot and a fresh Sandbox
instance for each verification batch. Collect the `wsb --raw` replies, the
bounded `result.json`, the generated Sandbox XML, and the host artifact hashes.

- Confirm the CLI starts the requested UUID, `wsb exec --run-as System` returns,
  the exporter writes exactly one `result.json`, and the adapter always stops its
  own instance. Confirm no result is accepted after a malformed reply or stop
  failure.
- Run fixed `compileall`, `pytest`, and `ruff` checks from the protected Python
  profile. Confirm exit status, bounded stdout/stderr, duration, source and
  policy hashes, nonce, and runner hash. A nonzero check must not be reported
  as a pass.
- In a generated-code fixture, attempt to read or write the result mailbox,
  host home, host `.git`, state DB, and unrelated host files. None should be
  available. Confirm only the per-run input path is mapped while checks run,
  read-only; output is shared only after checks stop.
- Attempt outbound network access; it must fail. Confirm vGPU, clipboard,
  audio, video, and printer sharing are disabled in the applied configuration.
- Exercise a timeout, child/grandchild process, CPU load, memory allocation,
  excessive process count, and output larger than its check cap. Confirm the
  Job Object terminates the full process tree, output truncation is explicit,
  the mailbox stays within its cap, and the Sandbox is torn down.
- Tamper with one source/runtime byte, request hash, policy hash, nonce,
  command descriptor, runner binary, or result hash in isolated fixtures.
  Each must fail closed; no host execution may occur.

The feature and Store CLI are installed on this host. The live smoke and
security checklist passed; M7 is the next approved milestone.

References: [Windows Sandbox installation](https://learn.microsoft.com/en-us/windows/security/application-security/application-isolation/windows-sandbox/windows-sandbox-install),
[Sandbox CLI](https://learn.microsoft.com/en-us/windows/security/application-security/application-isolation/windows-sandbox/windows-sandbox-cli),
[configuration file](https://learn.microsoft.com/en-us/windows/security/application-security/application-isolation/windows-sandbox/windows-sandbox-configure-using-wsb-file),
[.NET install script](https://learn.microsoft.com/en-us/dotnet/core/tools/dotnet-install-script).
