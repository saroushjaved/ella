# Repository consolidation report — 2026-11-15

## Starting state

- Canonical repository: `D:\003-Work\002-Ella\ella_v1`, branch `main`, clean at `983a8e7f35ed57c23bcbcacfc78d17b3e9c248a0` (`Expose Qt runtime to Windows CI tests`), 124 tracked files, remote `origin/main` at the same commit.
- Import source: `D:\003-Work\007-Agentic_Handler`, unborn `master`, no commits, no branches containing history, zero tracked files. Its implementation was untracked, so no source history could be imported.
- Neither repository contained an `AGENTS.md` at inspection time.
- Migration branch: `codex/consolidate-ella-engine` in the existing ELLA repository.

## Filesystem import

The import used an explicit filesystem inventory, not `git ls-files`. `handler-import-manifest.csv` records every selected relative path, byte count, and pre-import SHA-256. Selected material comprises the root Python manifest/lock/version/ignore and handoff files plus source, tests, scripts, and documentation. Generated `bin/`, `obj/`, bytecode, caches, logs, `.git`, `.venv`, `.tools`, build trees, and temporary test trees were excluded. Destination hashes were checked before migration edits; `import-verification.txt` records the result.

Intentional post-verification edits are limited to active development guidance: the root unified documents/workflow, root ignore/CI changes, and active engine setup/operations examples that must use `engine/`. Historical reports, sealed evidence references, old hashes, and original command records remain truthful and unchanged.

## External assets and evidence retained

The old Handler directory remains intact. Its ignored `logs/` and `build/` trees contain qualification records, sealed artifacts, run metadata, databases, benchmark outputs, and long-path operational state. `.venv/`, `.tools/`, `.cache/`, pytest/ruff caches, and temporary test roots are reproducible tooling/caches and were not copied. Any VM disks, model weights, live databases, and machine-specific executables remain in their original configured locations. They were not moved, deleted, or added to Git. A later operational qualification must explicitly relocate/configure required assets and create new evidence for the destination source/build.

## Compatibility and path handling

The Python package remains `localforge`; the `localforge` CLI and MCP module entry point remain. CMake and Python manifests stay separate. Root `scripts/check.ps1` derives paths from its own location and changes working directory for each component. Historical absolute paths are preserved. Machine-specific Codex/VM/model configuration remains explicit and is not silently redirected.

## Validation record

All commands below ran from the canonical destination unless noted.

- Import reconciliation: 468 files, 4,081,802 bytes; every unedited destination file matched its pre-import SHA-256. The two active documentation edits are separately identified below.
- The apparent 468-manifest/462-tracked difference is exactly six generated `src/localforge.egg-info` files (`PKG-INFO`, `SOURCES.txt`, `dependency_links.txt`, `entry_points.txt`, `requires.txt`, and `top_level.txt`). They are reproducible packaging metadata covered by ignore rules; all required source and configuration files are tracked.
- Environment: `uv sync --locked --dev --offline` created `engine/.venv` with Python 3.12.12 and the locked packages. The old environment was not copied. The old uv cache/interpreter were used only as offline bootstrap inputs.
- Package origin: isolated import resolved to `engine/src/localforge/__init__.py`. `python -m localforge --help` and `python -m localforge.mcp.server --help` exited 0 without launching work.
- Focused recovery regression: 2 passed.
- Engine full suite after migration fix: 1,252 passed, 8 skipped in 584.39 seconds. Root `scripts/check.ps1 -Component Engine` independently passed with the same 1,252/8 result in 557.80 seconds.
- The eight skips are explicit prerequisites: three pinned Ruff benchmark fixtures not prepared, four fixed .NET guest-runner hash checks not built, and one known Windows symlink-privilege skip. No tests or fixtures were weakened.
- ELLA configure/build/test and `scripts/check.ps1 -Component All` are blocked before compilation: the installed pinned Qt 6.11.1 MinGW SDK lacks the separately published Qt PDF extension (`Qt6PdfConfig.cmake`). The repository's verified `scripts/install_qt_pdf_extension.ps1` is the documented prerequisite. It was not downloaded or installed during this migration.
- Nested repository check found only the canonical root `.git`.
- Root-authored diff whitespace checks passed. The imported source retains pre-existing trailing-whitespace findings (notably the vendored `dotnet-install.ps1`) so its manifest hashes remain truthful. Generated/ignored and credential-pattern review found no imported environment, cache, build tree, real `.env`, private key, or real token; the only token-shaped match is an intentional redaction-test fixture.

The first full engine run found one migration-caused failure: an incomplete attempt directory inherited the parent ELLA Git context and was mistaken for a materialized worktree. `engine/src/localforge/repository/worktrees.py` now requires the worktree's own `.git` file before reading `HEAD`; the existing crash-recovery regression then passed. This preserves the security boundary and fixes nested-monorepo recovery without broad skips.

Intentional post-verification edits are:

- `engine/docs/operations.md` and `engine/docs/benchmarks.md`: active setup examples now use the destination environment and explicit external assets.
- `engine/src/localforge/repository/worktrees.py`: monorepo-safe partial-worktree recovery described above.
- Root README/instructions/architecture/roadmap/progress/check workflow, CI, and ignore rules.

Repository validation did not run inference, paid APIs, benchmark controllers, VM provisioning, or production operations. Handler M11/release acceptance remains open; moving source does not transfer qualification.

## Exact integration next step

Create a decision record for a versioned local desktop-to-engine protocol and threat model. Then implement a fake-engine vertical slice: desktop lifecycle adapter and client, health/capabilities, bounded request, progress events, cancellation, and result/error mapping, with tests on both sides. Real execution and voice remain later work.
