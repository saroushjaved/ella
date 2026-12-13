# ELLA development instructions

The canonical repository is `D:\003-Work\002-Ella\ella_v1`. Work on the desktop application and its execution engine in this repository; `D:\003-Work\007-Agentic_Handler` is retained migration evidence, not an active checkout.

## Layout and boundaries

- The repository root is the existing C++/Qt/QML ELLA desktop application and local knowledge library.
- `engine/` is the Python `localforge` execution engine. Keep its CLI and MCP interfaces compatible.
- Do not rename the historical `appSecondBrain` executable, combine build systems, or make either component import code from the old Handler directory.
- Runtime integration between the desktop process and engine is not implemented yet. Changes across that future boundary need tests in both components and an update to `docs/architecture.md`.

## Commands

Run root orchestration from the repository root:

```powershell
./scripts/check.ps1 -Component Ella
./scripts/check.ps1 -Component Engine
./scripts/check.ps1 -Component All
```

ELLA uses CMake with Qt 6.11.1 and MinGW 13.1. Engine commands run from `engine/`; use `uv sync --locked --dev`, then `uv run --offline pytest -q`. Do not copy or depend on the old `.venv`.

## Working agreements

- Preserve security boundaries, deterministic verification, budgets, provider abstractions, and offline test behavior.
- Do not run inference, paid APIs, benchmark controllers, VM provisioning, or production operations without explicit authorization.
- Update root `progress.md` whenever repository-level status changes. Update `engine/progress.md` for detailed engine milestone history.
- Root `docs/roadmap.md` is the shared current roadmap. `engine/implementation.md`, `engine/progress.md`, and historical reports are handoffs/evidence, not current root instructions.
- Keep generated environments, caches, logs, model weights, VM disks, databases, and operational state out of Git.
