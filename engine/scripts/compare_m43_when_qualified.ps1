# Local comparisons are authorized only after the model evidence gate passes.
$ErrorActionPreference = 'Stop'
$workspacePath = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
Set-Location -LiteralPath $workspacePath
$reportPath = 'logs/m11-v42-local-comparison-status-20261101.json'
$report = [ordered]@{ status='waiting_for_model_qualification'; cloud_calls_authorized=$false; release_gate_passed=$false }
try {
    $finalizer = Get-Content -Raw 'build/m43candidate1/finalization-process.json' | ConvertFrom-Json
    $report | ConvertTo-Json | Set-Content -LiteralPath $reportPath -Encoding utf8
    $process = Get-Process -Id $finalizer.pid -ErrorAction SilentlyContinue
    if ($process) { $process.WaitForExit(66000000) | Out-Null }
    $qualification = Get-Content -Raw 'logs/m11-v42-finalization-status-20261101.json' | ConvertFrom-Json
    if ($qualification.status -ne 'model_qualified') { throw 'Model qualification did not pass; comparisons were not started.' }
    $report.status = 'running_local_comparisons'
    $report | ConvertTo-Json | Set-Content -LiteralPath $reportPath -Encoding utf8
    & '.venv/Scripts/python.exe' 'scripts/continue_qualified_local_comparisons.py' --root 'build/m43candidate1'
    if ($LASTEXITCODE -ne 0) { throw 'Local comparison runner failed; inspect retained evidence.' }
    $summary = Get-Content -Raw 'build/m43candidate1/summary.json' | ConvertFrom-Json
    $local = @($summary.results | Where-Object { $_.trial -match '/w[12]-s1-r[01]-a0/r\d+$' })
    $report.completed_local_trials = $local.Count
    if ($local.Count -ne 36 -or @($local | Where-Object { $_.metrics.unavailable_measurements.Count -gt 0 }).Count) {
        throw 'Local comparisons remain incomplete or contain unavailable measurements.'
    }
    $report.status = 'local_comparisons_complete'
    $report.next_gate = 'Supervisor comparisons need separate explicit cloud authorization.'
} catch {
    $report.status = 'stopped'
    $report.error = $_.Exception.Message
} finally {
    $report.updated_at = [DateTimeOffset]::UtcNow.ToString('o')
    $report | ConvertTo-Json | Set-Content -LiteralPath $reportPath -Encoding utf8
}
if ($report.status -eq 'stopped') { exit 1 }
