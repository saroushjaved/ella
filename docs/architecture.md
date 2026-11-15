# Unified architecture

ELLA has two independently buildable components in one repository.

## Desktop and knowledge library

The repository root contains the existing Qt/QML application. Its C++ services own catalog persistence, extraction/indexing, search, notes, optional components, packaging, and the desktop UI. Its build remains CMake-based and the executable remains `appSecondBrain` for compatibility.

## Internal execution engine

`engine/` contains the Python package `localforge`. It owns deterministic orchestration, durable execution state, repository/worktree operations, typed agent tools, verification, sandbox boundaries, model-provider interfaces, recovery, CLI, and MCP surfaces. It retains its own `pyproject.toml`, lockfile, tests, scripts, and detailed historical handoffs.

## Boundary status

There is currently no runtime bridge. The desktop application must not silently launch work or import from the historical Handler checkout. A future integration should define a versioned, authenticated local protocol; explicit lifecycle and cancellation; bounded requests; observable progress; and a clear separation between user knowledge data and engine operational state. Both components must remain independently testable.

Large or machine-specific assets—VM disks, model weights, live databases, qualification trees, and operational logs—remain external and must be supplied through explicit configuration rather than committed paths.
