# Preserve the interrupted run as recovery evidence, then qualify a clean cohort.
$ErrorActionPreference = 'Stop'
function Get-PointerHash([string]$Path) {
    $algorithm = [System.Security.Cryptography.SHA256]::Create()
    $stream = [System.IO.File]::OpenRead($Path)
    try { return [BitConverter]::ToString($algorithm.ComputeHash($stream)).Replace('-', '') }
    finally { $stream.Dispose(); $algorithm.Dispose() }
}
$workspacePath = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
Set-Location -LiteralPath $workspacePath
$pointer = Join-Path $workspacePath 'build/linux-vm/benchmark-qualification.json'
$held = Join-Path $workspacePath 'build/linux-vm/benchmark-qualification-m40-recovery-hold.json'
$reportPath = Join-Path $workspacePath 'logs/m11-v40-recovery-continuation-20261101.json'
$report = [ordered]@{ started_at=[DateTimeOffset]::UtcNow.ToString('o'); status='waiting_for_recovery' }
if (Test-Path -LiteralPath $held) { throw 'Existing hold requires inspection.' }
$pointerHash = Get-PointerHash $pointer
$report.pointer_sha256 = $pointerHash
Move-Item -LiteralPath $pointer -Destination $held
try {
    $processRecord = Get-Content -Raw 'build/m40candidate1/qualification-process.json' | ConvertFrom-Json
    $report.recovery_pid = $processRecord.pid
    $report | ConvertTo-Json | Set-Content -LiteralPath $reportPath -Encoding utf8
    $running = Get-Process -Id $processRecord.pid -ErrorAction SilentlyContinue
    if ($running) { $running.WaitForExit(7500000) | Out-Null }
    if (Get-Process -Id $processRecord.pid -ErrorAction SilentlyContinue) { throw 'Recovery process exceeded its bounded deadline.' }
    $trial = Get-Content -Raw 'build/m40candidate1/expense_cli/w1-s1-r1-a0/r001/record.json' | ConvertFrom-Json
    if ($trial.status -ne 'complete' -or -not $trial.result.acceptance_success) {
        throw 'Recovery project did not pass; inspect retained evidence before another trial.'
    }
    $report.recovery_accepted = $true
    $report.recovery_excluded_from_qualification = 'Interrupted sampling and offline wall time; retain as recovery evidence.'
} catch {
    $report.status = 'stopped'
    $report.error = $_.Exception.Message
} finally {
    if ((Get-PointerHash $held) -ne $pointerHash) { throw 'Held native pointer changed.' }
    if (Test-Path -LiteralPath $pointer) { throw 'Native pointer replaced during recovery hold; inspect both files.' }
    Move-Item -LiteralPath $held -Destination $pointer
    $report.pointer_restored = $true
    $report | ConvertTo-Json | Set-Content -LiteralPath $reportPath -Encoding utf8
}
if ($report.status -eq 'stopped') { exit 1 }
& (Join-Path $PSScriptRoot 'start_m40_qualification.ps1') -Root 'build/m40candidate2'
$report.status = 'fresh_cohort_started'
$report.finished_at = [DateTimeOffset]::UtcNow.ToString('o')
$report | ConvertTo-Json | Set-Content -LiteralPath $reportPath -Encoding utf8
