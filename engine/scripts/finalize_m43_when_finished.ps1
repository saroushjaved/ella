# Finalize only after the clean qualification process exits and every gate passes.
$ErrorActionPreference = 'Stop'
$workspacePath = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
Set-Location -LiteralPath $workspacePath
$recordPath = Join-Path $workspacePath 'logs/m11-v42-finalization-status-20261101.json'
$record = [ordered]@{ started_at=[DateTimeOffset]::UtcNow.ToString('o'); status='waiting_for_trials'; cloud_calls=0 }
try {
    $worker = Get-Content -Raw 'build/m43candidate1/qualification-process.json' | ConvertFrom-Json
    $record.worker_pid = $worker.pid
    $record | ConvertTo-Json | Set-Content -LiteralPath $recordPath -Encoding utf8
    $process = Get-Process -Id $worker.pid -ErrorAction SilentlyContinue
    if ($process) { $process.WaitForExit(65400000) | Out-Null }
    if (Get-Process -Id $worker.pid -ErrorAction SilentlyContinue) { throw 'Qualification exceeded its bounded total deadline.' }
    & '.venv/Scripts/python.exe' 'scripts/finalize_local_model_qualification.py' --root 'build/m43candidate1'
    if ($LASTEXITCODE -ne 0) { throw 'Finalizer refused incomplete, failed, or unmeasured qualification evidence.' }
    $record.status = 'model_qualified'
} catch {
    $record.status = 'not_qualified'
    $record.error = $_.Exception.Message
} finally {
    $record.finished_at = [DateTimeOffset]::UtcNow.ToString('o')
    $record | ConvertTo-Json | Set-Content -LiteralPath $recordPath -Encoding utf8
}
if ($record.status -ne 'model_qualified') { exit 1 }
