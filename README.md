# ELLA

ELLA is a private, local-first personal-assistant product for Windows. This repository now contains both its desktop knowledge workspace and its internal execution engine.

- The existing C++/Qt/QML application indexes local folders, searches and previews sources, and creates source-linked Markdown knowledge.
- `engine/` contains LocalForge, the deterministic Python execution engine with its existing CLI and MCP interfaces.

The desktop includes a guarded execution lab and a grounded conversational Assistant. The Assistant retrieves bounded passages from the local index, validates citations before persistence, keeps memory under explicit user approval, and can prepare—but never authorize—an execution draft.

## What works today

ELLA's 1.0 release candidate provides watched folders, extraction and indexing, keyword and optional semantic search, previews, annotations, notes, backup/restore, and verified optional components. The core is local-first and remains useful without an account or network connection.

The engine provides deterministic orchestration, durable state, worktree/exchange handling, typed tools, worker/reviewer protocols, sandbox and verification controls, scheduling, CLI/recovery operations, MCP support, and benchmark tooling. Its offline suite is preserved. M11/release acceptance remains open: the current source needs fresh native and operational qualification, and caller-local model repair quality remains unresolved.

## Setup and checks

From `D:\003-Work\002-Ella\ella_v1`:

```powershell
# ELLA (Qt 6.11.1, MinGW 13.1 x64)
cmake -S . -B build-dev -G "MinGW Makefiles" `
  -DCMAKE_BUILD_TYPE=Debug `
  -DELLA_RELEASE_VERSION=1.0.0-dev `
  -DELLA_RELEASE_CHANNEL=dev `
  -DELLA_BUILD_ID=local-dev
cmake --build build-dev -j 4
ctest --test-dir build-dev --output-on-failure -C Debug

# Engine (Python 3.12 and uv)
Push-Location engine
uv sync --locked --dev
uv run --offline python -I -c "import localforge; print(localforge.__file__)"
uv run --offline pytest -q
Pop-Location

# Unified entry point
./scripts/check.ps1 -Component All
```

Run `build-dev\appSecondBrain.exe`; the historical executable name remains for upgrade compatibility. `uv run --offline localforge --help` and `uv run --offline python -m localforge.mcp.server --help` inspect engine entry points without starting work.

To demonstrate the integration, keep `engine/.venv` synchronized, launch `build-dev\appSecondBrain.exe`, select **Execution lab**, choose a deterministic scenario, and run or cancel a simulation. The app owns the fake endpoint (`python -I -m localforge.integration.fake_engine`) and shuts it down with the desktop process.

To use the Core Assistant, index at least one source, open **Settings → Assistant provider**, and explicitly choose either a loopback OpenAI-compatible local endpoint or the optional fixed-destination cloud provider. Then open **Assistant** and ask a question. Answers cite only retrieved passages; selecting a citation reopens its Reader location. **Memory** lets you write suggestions, approve or reject them separately, and edit or delete approved memories. The composer’s **Prepare execution draft** route creates a durable draft linked to a completed answer; **Review in Execution lab** transfers only its objective and still requires the normal fresh project snapshot and explicit confirmation.

No provider is selected automatically. Local failure never falls back to cloud, cloud keys are Windows-protected and write-only in the UI, and simulation cannot be used from the product Assistant. The offline test endpoint remains available only to the assistant test target.

To connect the panel to one existing LocalForge project and conductor, set the fixed configuration before launch:

```powershell
$env:ELLA_ENGINE_MODE = 'real'
$env:ELLA_LOCALFORGE_STATE_ROOT = 'D:\path\to\existing-state'
$env:ELLA_LOCALFORGE_PROJECT_ID = '00000000-0000-4000-8000-000000000000'
.\build-dev\appSecondBrain.exe
```

Real mode performs a read-only health/status request at connection. It never initializes a project and does not automatically start a conductor. Run/resume remains disabled until the user explicitly confirms the configured project in the panel. The task text is a local user-facing description; project authority remains the preconfigured UUID and LocalForge's durable state.

Before a real run, the Execution lab refreshes an authenticated project snapshot and displays its UUID, lifecycle state, and durable version. Authorization is bound to that exact version. If LocalForge changes before submission, the bridge rejects the request and requires another refresh and confirmation.

While a runnable snapshot remains displayed, ELLA checks it through the same authenticated status boundary every two seconds with at most one request in flight. A version, lifecycle state, or run-eligibility change clears the displayed snapshot and confirmation immediately; submission still performs the independent version check.

The test suite includes a model-free real-boundary fixture. It creates a temporary Git repository and `ready` LocalForge project through typed control APIs, crosses the actual Qt subprocess and authenticated named-pipe path, then advances only that temporary project to prove stale authorization is rejected without starting execution.

The same values can now be configured under **Settings → Local execution engine**. ELLA validates existing absolute state/assets folders and an optional existing TOML file of at most 1 MiB before saving them locally. Start or connect to the conductor, choose **Discover**, and select one of the bounded safe project summaries returned through the authenticated pipe. **Start configured conductor** launches only the fixed `localforge.conductor.server` module. **Stop ELLA-owned conductor** never targets an externally started process. Environment-variable launch may still pin a UUIDv4 project directly for automation.

See [architecture](docs/architecture.md), [roadmap](docs/roadmap.md), [Windows developer setup](docs/developer-setup-windows.md), and the [migration report](docs/migration/consolidation-2026-11-15.md).

ELLA is Apache-2.0 licensed. Dependencies and optional models retain their own licenses; see [third-party notices](docs/THIRD-PARTY-NOTICES.md).
