[CmdletBinding()]
param(
    [ValidateSet('Ella', 'Engine', 'All')]
    [string]$Component = 'All',
    [string]$BuildDirectory = 'build-dev'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot

function Invoke-Checked([scriptblock]$Command, [string]$WorkingDirectory) {
    Push-Location $WorkingDirectory
    try {
        & $Command
        if ($LASTEXITCODE -ne 0) { throw "Command failed with exit code $LASTEXITCODE in $WorkingDirectory" }
    } finally { Pop-Location }
}

if ($Component -in @('Ella', 'All')) {
    $build = Join-Path $root $BuildDirectory
    Invoke-Checked { cmake -S . -B $build -G 'MinGW Makefiles' '-DCMAKE_BUILD_TYPE=Debug' '-DELLA_RELEASE_VERSION=1.0.0-dev' '-DELLA_RELEASE_CHANNEL=dev' '-DELLA_BUILD_ID=local-dev' } $root
    Invoke-Checked { cmake --build $build -j 4 } $root
    Invoke-Checked { ctest --test-dir $build --output-on-failure -C Debug } $root
}

if ($Component -in @('Engine', 'All')) {
    $engine = Join-Path $root 'engine'
    $uv = Get-Command uv -ErrorAction SilentlyContinue
    $python = Join-Path $engine '.venv\Scripts\python.exe'
    if ($uv) {
        Invoke-Checked { & $uv.Source sync --locked --dev } $engine
    } elseif (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
        throw 'uv is required to create the locked engine environment.'
    }
    Invoke-Checked { & $python -I -c "import localforge, pathlib; p=pathlib.Path(localforge.__file__).resolve(); expected=pathlib.Path.cwd().joinpath('src').resolve(); assert expected in p.parents, f'unexpected import: {p}'; print(p)" } $engine
    Invoke-Checked { & $python -m localforge --help } $engine
    Invoke-Checked { & $python -m localforge.mcp.server --help } $engine
    Invoke-Checked { & $python -m pytest -q } $engine
}
