# Unified progress

## Current state — 2026-11-15

Repository consolidation is implemented, and the first desktop-to-engine integration slice is implemented on `codex/ella-fake-engine-integration`.

- The existing Qt/QML application and Git history remain at the repository root.
- Handler source, tests, scripts, documentation, and dependency locks are under `engine/` as package `localforge`.
- Root instructions, architecture, roadmap, CI coverage, and `scripts/check.ps1` define one development workflow.
- The old `D:\003-Work\007-Agentic_Handler` directory remains intact as historical evidence and backup.
- A versioned, bounded JSON-lines subprocess contract connects the Qt execution service to a deterministic Python fake engine.
- The Execution lab shows availability, starts scenarios, streams ordered progress, cancels, and displays terminal results.
- Success, failure, cancellation, timeout, malformed response, and disconnect scenarios are deterministic and perform no real work.
- The Qt PDF 6.11.1 prerequisite is installed from the pinned, hash-verified archive; the desktop baseline builds and tests successfully.
- The manifest/tracked six-file difference is generated `localforge.egg-info` metadata, not omitted source/configuration.

Detailed engine history remains in `engine/progress.md` and `engine/implementation.md`. At migration time M11 is still `in_progress`, release acceptance is false, and source identity `4af7a64f84acb6de42a911c660bddfc675983a745915419945cab08c594fd81c` requires fresh native/operational qualification. Historical qualification remains attributed to the original source identities. Caller-local repair quality, profile promotion, and an eligible nine-trial cohort remain unresolved.

## Integration validation — 2026-11-15

- `./scripts/check.ps1 -Component Ella` from the repository root: exit 0; build succeeded; 3/3 Qt tests passed in 5.90 seconds after the integration (baseline before editing was 2/2 in 3.49 seconds).
- `engine/.venv/Scripts/python.exe -m pytest -q engine/tests/integration/test_ella_protocol.py`: exit 0; 7 passed in 0.12 seconds.
- `ctest --test-dir build-dev --output-on-failure -R ella_execution_service_tests`: exit 0; the desktop/fake-engine scenario suite passed in 3.71 seconds.
- `engine/.venv/Scripts/python.exe -m pytest -q` from `engine/`: exit 0; 1,259 passed, 8 skipped in 538.40 seconds. The skips remain the three unprepared pinned Ruff fixtures, four unbuilt fixed .NET guest-runner checks, and the known Windows symlink-privilege case.
- `./scripts/check.ps1 -Component All` from the repository root: exit 0; desktop build and 3/3 tests passed in 6.87 seconds, canonical import and CLI/MCP help passed, then 1,259 engine tests passed with the same 8 prerequisite skips in 539.78 seconds.
- The isolated import resolved to `engine/src/localforge/__init__.py`; 116 existing focused IPC/MCP tests passed in 0.82 seconds.

No inference, paid call, VM operation, generated-code execution, benchmark controller, or project mutation was performed. This milestone does not qualify engine M11 or resolve model repair quality.

## Next step

Implement a production adapter behind `ExecutionService` that launches/locates the LocalForge conductor, translates this narrow contract to its authenticated named-pipe control API, and maps durable status/cancellation back to the existing events. Keep real execution behind explicit user confirmation and retain the fake adapter for offline tests.
