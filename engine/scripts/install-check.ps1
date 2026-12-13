param(
    [string]$PythonPath = (Join-Path $PSScriptRoot '..\.venv\Scripts\python.exe'),
    [string]$LogDirectory = (Join-Path $PSScriptRoot ('..\logs\m0\' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff')))
)
# This script inspects only. It does not install software or enable Windows features.
$ErrorActionPreference = 'Stop'
$WorkspaceRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
if (-not (Test-Path -LiteralPath $PythonPath -PathType Leaf)) {
    throw "A real project Python is required. Follow docs/setup-windows.md, or supply -PythonPath."
}
$PythonPath = (Resolve-Path -LiteralPath $PythonPath).Path
$pathPrepend = @((Join-Path $WorkspaceRoot '.tools\uv\bin'), (Split-Path -Parent $PythonPath))
$env:PATH = ($pathPrepend -join ';') + ';' + $env:PATH
if (Test-Path -LiteralPath $LogDirectory) {
    throw 'Choose a new log directory to preserve previous verification evidence.'
}
$logParent = Split-Path -Parent $LogDirectory
if (-not (Test-Path -LiteralPath $logParent)) {
    New-Item -ItemType Directory -Path $logParent -Force | Out-Null
}
New-Item -ItemType Directory -Path $LogDirectory -ErrorAction Stop | Out-Null
$LogDirectory = (Resolve-Path -LiteralPath $LogDirectory).Path
$resultFile = Join-Path $LogDirectory 'doctor.json'
$stdoutFile = Join-Path $LogDirectory 'stdout.log'
$stderrFile = Join-Path $LogDirectory 'stderr.log'
$manifestFile = Join-Path $LogDirectory 'manifest.json'
$record = [ordered]@{
    timestamp = (Get-Date).ToUniversalTime().ToString('o')
    command = @($PythonPath, '-m', 'localforge', 'doctor', '--output', $resultFile)
    cwd = (Get-Location).Path
    environment_overrides = @{ PATH_prepend = $pathPrepend }
    status = 'launching'
    exit_code = $null
    duration_ms = $null
    timed_out = $false
    termination = $null
    pending_processes = @()
    files = @()
}
function Write-Manifest([object]$Value) {
    $temporary = $manifestFile + '.tmp'
    $Value | ConvertTo-Json -Depth 8 | Out-File -LiteralPath $temporary -Encoding utf8
    Move-Item -LiteralPath $temporary -Destination $manifestFile -Force
}
Write-Manifest $record
$arguments = '-m localforge doctor --output "' + $resultFile + '"'
$watch = [System.Diagnostics.Stopwatch]::StartNew()
$process = Start-Process -FilePath $PythonPath -ArgumentList $arguments `
    -RedirectStandardOutput $stdoutFile -RedirectStandardError $stderrFile `
    -WindowStyle Hidden -PassThru
$record.status = 'running'
$record.pending_processes = @(@{
    pid = $process.Id
    started_at = $process.StartTime.ToUniversalTime().ToString('o')
    executable = $PythonPath
    argv = $record.command
    cwd = $record.cwd
    stdout = $stdoutFile
    stderr = $stderrFile
})
Write-Manifest $record
try {
    if (-not $process.WaitForExit(180000)) {
        $record.timed_out = $true
        $taskkill = Join-Path $env:SystemRoot 'System32\taskkill.exe'
        & $taskkill /PID $process.Id /T /F 1> $null 2> $null
        $record.termination = 'taskkill_tree'
        $process.WaitForExit(5000) | Out-Null
    }
} finally {
    if (-not $process.HasExited) {
        $process.Kill()
        $record.termination = 'direct_kill'
        $process.WaitForExit()
    }
    $watch.Stop()
    $record.status = 'process_ended'
    if ($process.HasExited) { $record.exit_code = $process.ExitCode }
    $record.duration_ms = $watch.ElapsedMilliseconds
    $record.pending_processes = @()
    Write-Manifest $record
}
$probeExit = $process.ExitCode
$record = [ordered]@{
    timestamp = $record.timestamp
    command = $record.command
    cwd = $record.cwd
    environment_overrides = $record.environment_overrides
    status = 'complete'
    exit_code = $probeExit
    duration_ms = $watch.ElapsedMilliseconds
    timed_out = $record.timed_out
    termination = $record.termination
    pending_processes = @()
    files = @(Get-ChildItem -LiteralPath $LogDirectory -File | Where-Object {
        $_.FullName -ne $manifestFile
    } | ForEach-Object {
        @{ path = $_.FullName; sha256 = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash }
    })
}
Write-Manifest $record
Write-Output "Doctor exit: $probeExit. Evidence: $LogDirectory"
exit $probeExit
