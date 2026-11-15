# Unified architecture

ELLA has two independently buildable components in one repository.

## Desktop and knowledge library

The repository root contains the existing Qt/QML application. Its C++ services own catalog persistence, extraction/indexing, search, notes, optional components, packaging, and the desktop UI. Its build remains CMake-based and the executable remains `appSecondBrain` for compatibility.

## Internal execution engine

`engine/` contains the Python package `localforge`. It owns deterministic orchestration, durable execution state, repository/worktree operations, typed agent tools, verification, sandbox boundaries, model-provider interfaces, recovery, CLI, and MCP surfaces. It retains its own `pyproject.toml`, lockfile, tests, scripts, and detailed historical handoffs.

## Desktop execution boundary

The first integration slice is a deterministic fake endpoint owned by the desktop process. `ExecutionService` communicates asynchronously over private standard I/O pipes using the versioned, bounded contract in [ADR 0001](decisions/0001-desktop-engine-boundary.md). UI, transport/lifecycle, protocol validation, and simulation behavior remain separate. The endpoint exposes no shell or filesystem operations and performs no inference or mutation.

The production adapter preserves the UI-facing contract and bridges it to LocalForge's current-user authenticated named pipe and durable operation model. Configuration fixes one existing state root and project UUID before process launch; UI frames cannot select repositories, projects, commands, plans, or paths. Health is read-only, run/resume requires an explicit per-run confirmation, cancellation uses the current durable project version, and progress comes from bounded status reports. The bridge never starts a conductor or initializes a project. It does not import from the historical Handler checkout or bypass conductor security boundaries.

Large or machine-specific assets—VM disks, model weights, live databases, qualification trees, and operational logs—remain external and must be supplied through explicit configuration rather than committed paths.
