# Windows setup and M0 verification

M0 implements a prerequisite checker. Missing prerequisites produce actionable
`block` results; a .NET runtime does not count as an SDK. Tool discovery is not
evidence that model inference or Sandbox execution works. Those gates belong to
M8 and M6 respectively. No doctor command installs software or enables features.

## Development environment

Use native Windows x64, CPython 3.12 or later, Git, ripgrep, and uv. The initial
development-tool pin is uv 0.10.9; `uv.lock` pins pytest and its dependencies.
There are no application dependencies in M0. Setuptools 80.9.0 is the pinned
packaging backend. Pydantic and other application dependencies belong to later milestones.

For a normal independent setup, install Python x64 from python.org and uv using
the official installation instructions, then run from the repository root:

```powershell
uv sync --locked --python 3.12.12
.\.venv\Scripts\Activate.ps1
python -m pytest -q
python -m localforge doctor
```

The initial session used the app's bundled Python only to bootstrap uv. That
runtime resets PATH at startup, so the project uses standalone Python 3.12.12,
pinned in `.python-version`. To reproduce this session without changing system PATH:

```powershell
$bootstrapPython = 'C:\Users\PC\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'
& $bootstrapPython -m pip --isolated install --index-url https://pypi.org/simple --target .tools/uv --cache-dir .cache/pip uv==0.10.9
$env:UV_CACHE_DIR = Join-Path $PWD '.cache/uv'
$env:PATH = (Join-Path $PWD '.tools/uv/bin') + ';' + $env:PATH
uv python install 3.12.12 --install-dir .tools/python --no-bin
$projectPython = Join-Path $PWD '.tools/python/cpython-3.12.12-windows-x86_64-none/python.exe'
uv sync --locked --python $projectPython --no-python-downloads
.\.venv\Scripts\Activate.ps1
```

If uv's download transport repeatedly stalls, the pinned archive used in this
workspace is:

```text
https://releases.astral.sh/github/python-build-standalone/releases/download/20260211/cpython-3.12.12%2B20260211-x86_64-pc-windows-msvc-install_only_stripped.tar.gz
SHA-256: 93bf8e8c05ede0077b197a29c99ebdaf253497f27190097494265150b4e70ba8
```

Download it over HTTPS, compare the complete digest with the release API, then
extract its `python/` contents into
`.tools/python/cpython-3.12.12-windows-x86_64-none`. The M0 implementation used
that fallback after three interrupted uv downloads; the archive and incomplete
download directories remain ignored workspace cache/tool artifacts.

Only run the install/sync commands when preparing the environment. Doctor never
calls them. Bootstrap tools, caches, and the virtual environment are ignored by Git.

## Validation and exit codes

Run the approved checks in the activated project environment:

```powershell
py -3.12 --version
uv --version
git --version
rg --version
dotnet --info
nvidia-smi
python -m localforge doctor
python -m pytest -q
uv lock --check --offline
uv build --wheel --offline
.\scripts\install-check.ps1
```

The optional `py` launcher can be absent while an explicitly selected Python works.
Record the failed launcher check and the successful interpreter path. Do not report
the entire machine as lacking Python merely because a PATH entry is a Store alias.

`doctor` prints one JSON document. `--output <new-file>` optionally preserves the
same document; it refuses to overwrite existing evidence. Without `--output`,
doctor leaves no report file in the workspace.

- Exit 0: no blocked checks (warnings may remain).
- Exit 1: one or more blocked checks. This is a valid diagnostic result, not a crash.
- Exit 2: invalid CLI arguments, including an already-existing output file.
- `ready`: all discovered prerequisites have no block.
- `development_ready`: M0 Python/Git/ripgrep/uv prerequisites have no block.
- `required_for`: records the milestone that needs a capability; it does not waive it.

Every external probe has argv, cwd, observed exit code, elapsed milliseconds,
stdout/stderr (32 KiB each), truncation, timeout, and spawn error information.
Commands use executable/argument arrays without a shell and a 20-second deadline.
Probe output is actively drained through pipes while retaining at most 32 KiB per
stream, so unexpected volume cannot grow memory or temporary files without bound.
Truncated or timed-out evidence never passes a check. A timed-out Windows probe is
terminated with its process tree when the operating system permits it, and the
termination method is recorded.

The install-check wrapper saves doctor JSON, stdout, stderr, and a SHA-256 manifest
under a new `logs/m0/<timestamp>` directory. Logs remain local and should be reviewed
before sharing because they contain machine paths and hardware identifiers.

For one recorded acceptance run, execute `python scripts/validate-m0.py`. This
fixed development script runs the commands above (the wrapper is checked separately),
saves each command's stdout/stderr and timing, tracks its pending PID in
`commands.json`, and writes `summary.json`, JUnit results, and `sha256.json`.
It returns zero when M0 development prerequisites, tests, lock, and packaging pass.
`environment_ready` separately records later prerequisite blocks; a successful
checker validation does not mean Sandbox or inference is ready. It uses the
workspace uv installation and cached dependencies without downloading anything.
Each command stream is capped at 1 MiB and actively drained; truncation and process
tree cleanup are explicit in `commands.json`. Checkpoints use atomic replacement.
Package builds set `SOURCE_DATE_EPOCH=0`; the value is recorded with the other
validation environment overrides.

## Later build and execution prerequisites

### Windows Sandbox — M6

Windows 11 Pro is the selected host edition. Windows Sandbox requires firmware
virtualization and the Windows optional feature `Containers-DisposableClientVM`.
Inspection of the optional feature can require an elevated terminal. An access
denial is reported as unknown capability, never as proof that the feature is missing.

After explicit administrator approval, the documented setup command is:

```powershell
Enable-WindowsOptionalFeature -Online -FeatureName Containers-DisposableClientVM -All
```

Reboot if Windows requests it, update the Windows Sandbox app if necessary, then
check `wsb --help`. The doctor does not launch a VM. Network-disabled execution,
guest limits, protected checks, and capture of command output are implemented in M6.
There is no WSL, Docker, Podman, or unrestricted host-shell substitute in V0.1.

### Guest runner — M6

Install a supported .NET SDK, version 8 or later. `dotnet --info` can return success
with only runtimes installed, so doctor uses `dotnet --list-sdks` and checks SDK
versions. The runner target and build are verified in M6.

### Local inference build — M8

The approved candidate uses CUDA 12.8 Update 1, a CUDA-supported MSVC x64 toolset,
CMake, and RTX 5060 architecture `sm_120`. A newer Visual Studio installation alone
does not establish compatibility with that CUDA release. Doctor discovers C++ tools
with `vswhere`; it warns that the specific compiler must be qualified in M8.

Expose `nvcc` and `cmake` in a development terminal. `nvidia-smi` proves telemetry
availability only; the driver-reported CUDA value is not proof of an installed
CUDA toolkit. Do not replace the GPU driver, download model weights, or build
llama.cpp as part of the doctor.

## Sources

- [Python subprocess behavior](https://docs.python.org/3/library/subprocess.html)
- [uv project setup](https://docs.astral.sh/uv/concepts/projects/init/)
- [Pinned standalone Python release](https://github.com/astral-sh/python-build-standalone/releases/tag/20260211)
- [Pinned release asset metadata](https://api.github.com/repos/astral-sh/python-build-standalone/releases/tags/20260211)
- [Install Windows Sandbox](https://learn.microsoft.com/en-us/windows/security/application-security/application-isolation/windows-sandbox/windows-sandbox-install)
