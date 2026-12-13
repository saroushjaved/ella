# Start one hidden runner and retain the Windows process exit status.
$ErrorActionPreference = 'Stop'
$workspace = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$evidence = Join-Path $workspace 'logs/m11-v46-url2-20261105T202601Z'
$root = Join-Path $workspace 'build/m46u2'
$runner = Join-Path $workspace 'scripts/qualify_m46_url2.py'
$python = Join-Path $workspace '.venv/Scripts/python.exe'
$utf8 = [Text.UTF8Encoding]::new($false)

function Write-ExclusiveJson($path, $data) {
    $file = [IO.File]::Open($path, [IO.FileMode]::CreateNew)
    try {
        $bytes = $utf8.GetBytes(($data | ConvertTo-Json -Depth 6) + [Environment]::NewLine)
        $file.Write($bytes, 0, $bytes.Length)
        $file.Flush($true)
    } finally { $file.Dispose() }
}

if (Test-Path -LiteralPath $root) { throw "Trial root already exists: $root" }
foreach ($name in @('launch.json', 'launch-process.json', 'process.json', 'runner.stdout.txt',
                   'runner.stderr.txt', 'runner-exit.json')) {
    if (Test-Path -LiteralPath (Join-Path $evidence $name)) { throw "Existing output: $name" }
}
$ready = Join-Path $evidence 'readiness-pass.stdout.txt'
if ((Get-Content -Raw -LiteralPath (Join-Path $evidence 'readiness-pass.exit.txt')).Trim() -ne '0' -or
    (Get-Content -Raw -LiteralPath $ready | ConvertFrom-Json).status -ne 'passed') {
    throw 'A passing fresh readiness audit is required.'
}
if ((Get-Content -Raw -LiteralPath (Join-Path $evidence 'preflight.exit.txt')).Trim() -ne '0') {
    throw 'A passing wrapper preflight is required.'
}
$start = [DateTimeOffset]::UtcNow
$launch = [ordered]@{
    root = $root
    runner = $runner
    runner_sha256 = (Get-FileHash -LiteralPath $runner).Hash.ToLowerInvariant()
    launcher_sha256 = (Get-FileHash -LiteralPath $PSCommandPath).Hash.ToLowerInvariant()
    implementation_sha256 = 'fc1e3d62c727e2d375abacdbc9ed530db7be8aad3d3cc192660ddab349cda851'
    settings_sha256 = '4551409b16e6f9afb1e4c7a1128fe0f7b9f10d8fc41f8aab9ab8e4c32c628366'
    readiness_sha256 = (Get-FileHash -LiteralPath $ready).Hash.ToLowerInvariant()
    requested_executable = $python
    requested_command = ('"{0}" -B "{1}"' -f $python, $runner)
    started_utc = $start.ToString('o')
    deadline_utc = $start.AddSeconds(7200).ToString('o')
}
Write-ExclusiveJson (Join-Path $evidence 'launch.json') $launch
$owned = $null
$outcome = [ordered]@{ exit_code = $null; error = $null }
try {
    $parameters = @{
        FilePath = $python
        ArgumentList = ('-B "{0}"' -f $runner)
        WorkingDirectory = $workspace
        WindowStyle = 'Hidden'
        PassThru = $true
        RedirectStandardOutput = Join-Path $evidence 'runner.stdout.txt'
        RedirectStandardError = Join-Path $evidence 'runner.stderr.txt'
    }
    $owned = Start-Process @parameters
    $null = $owned.Handle
    $observed = Get-CimInstance Win32_Process -Filter "ProcessId = $($owned.Id)"
    Write-ExclusiveJson (Join-Path $evidence 'launch-process.json') ([ordered]@{
        launch_pid = $owned.Id
        process_creation_utc = $owned.StartTime.ToUniversalTime().ToString('o')
        executable = $observed.ExecutablePath
        command = $observed.CommandLine
    })
} catch {
    $outcome.error = $_.Exception.Message
} finally {
    if ($owned) {
        $owned.WaitForExit()
        $outcome.exit_code = $owned.ExitCode
    }
    $outcome.ended_utc = [DateTimeOffset]::UtcNow.ToString('o')
    Write-ExclusiveJson (Join-Path $evidence 'runner-exit.json') $outcome
}
if ($null -eq $outcome.exit_code) { exit 1 }
exit $outcome.exit_code
