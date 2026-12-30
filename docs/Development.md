# ELLA development

## Local setup

Use 64-bit CPython 3.12 or 3.13. These commands run from the repository root on Linux. Qt uses its offscreen platform in tests. Use a virtual environment for the native dependencies.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pytest -q
ruff check ella tests packaging/build.py
ruff format --check ella tests packaging/build.py
python -m tests.benchmark
```

Run `python -m ella` on a graphical desktop. Only the Windows distribution integrates the global shortcut and sign-in startup. Set `ELLA_HOME` to an empty local directory for development. A profile must never be shared between Linux and Windows processes. The shipped Windows app has its own private runtime.

`python -m tests.samples` compares the packaged OCR approach to the optional Tesseract command on generated text and ink strokes. For the additional synthetic font cases, pass the path of a directory with Debian's `fonts-dkg-handwriting`, `fonts-rufscript`, `fonts-dancingscript`, `fonts-kaushanscript` and `fonts-comic-neue`. Inputs never leave the test host.

## Structure

- `ella/__main__.py` owns one desktop instance per profile. A local user-only Qt pipe tells an existing instance to show its palette. There is no HTTP service.
- `desktop.py`, `settings.py`, `preview.py` and `style.py` implement the Qt Widgets interface. Search runs on a single background thread. An outdated query cannot replace a newer result. `platforms.py` handles Windows shortcuts, startup, document handlers and client configurations.
- `catalog.py` initializes SQLite in WAL mode. Sources, fingerprints, content hashes, passages, links, corrections and the FTS5 index share one database. Search ranks title, metadata and body hits with BM25. Sharing permissions apply before results are returned. MCP also checks each current path against its indexed revision.
- `worker.py` reconciles local paths, queues changed files and writes completed documents in transactions. Interrupted jobs remain pending. `documents.py` extracts content and renders previews in separate processes. OCR is imported only when needed. A page's correction is keyed by source, SHA-256 and page number.
- `mcp.py` implements the stdio tools subset of MCP using newline-delimited JSON-RPC. It opens a read-only connection for each call, validates inputs, limits output and rechecks after concurrent writes. `tests/test_mcp.py` exercises it with the official MCP Python client. See [MCP](MCP.md).

## Build the Windows artifacts

Use a Debian 13 x64 builder with Python and pip, NSIS 3.11 including its amd64 Unicode stub, and MinGW-w64 with its x86-64 binutils. For example, install `nsis`, `gcc-mingw-w64-x86-64-win32`, `binutils-mingw-w64-x86-64` and `python3-venv`. Run the following with a virtual environment active.

```sh
python packaging/build.py
cd dist
sha256sum -c SHA256SUMS.txt
```

The build downloads the official x64 CPython NuGet archive and the Windows wheels specified in `packaging/windows.lock`. It checks all hashes, extracts the selected modules and licenses, builds a native launcher and makes the installer and portable archive. Use `--offline` to reuse a verified cache. `--stage PATH` keeps an inspection copy in a new directory. No target code runs on the builder. To change dependencies, verify wheel provenance and licenses, update hashes and review layout and DLL dependencies before packaging. Keep release artifacts and profiles outside Git.

## Windows verification and CI

Use a clean account on a disposable Windows 11 x64 PC. A CI job can build on Debian 13, transfer `dist` plus `tests/windows_smoke.py` as build artifacts, then run the following in a Windows x64 job. A Windows Server runner verifies packaging and process behavior but does not replace a Windows 11 interactive check.

```powershell
$ErrorActionPreference = 'Stop'
$dir = Join-Path $env:LOCALAPPDATA 'Programs\ELLA Search'
if (Test-Path $dir) { throw 'Use a clean test account' }
$setup = Start-Process .\dist\ELLA-Setup.exe -ArgumentList '/S' -PassThru -Wait
if ($setup.ExitCode) { throw 'Install failed' }
& "$dir\runtime\python.exe" -I -B .\tests\windows_smoke.py
if ($LASTEXITCODE) { throw 'Installed app smoke test failed' }
Expand-Archive .\dist\ELLA-Portable.zip -DestinationPath .\build\portable
& ".\build\portable\ELLA\runtime\python.exe" -I -B .\tests\windows_smoke.py
if ($LASTEXITCODE) { throw 'Portable app smoke test failed' }
$uninstall = Start-Process "$dir\Uninstall.exe" -ArgumentList '/S' -PassThru -Wait
if ($uninstall.ExitCode -or (Test-Path "$dir\ELLA.exe")) { throw 'Uninstall failed' }
```

The script uses the packaged interpreter in isolated mode with a temporary profile and a system-only PATH. Verify the SHA-256 values before executing any artifact. On a real Windows 11 machine also check the tray, hotkey conflict handling, preview, opening originals, the registered Obsidian vault, sign-in startup after reboot and your preferred MCP client. Use synthetic files.
