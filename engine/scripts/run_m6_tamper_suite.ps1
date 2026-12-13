param(
    [string[]]$Cases = @('runtime', 'request_hash', 'policy_hash', 'nonce',
                         'command_descriptor', 'runner_binary', 'result_hash')
)

$ErrorActionPreference = 'Stop'
$workspace = Split-Path -Parent $PSScriptRoot
$python = Join-Path $workspace '.venv\Scripts\python.exe'
$script = Join-Path $PSScriptRoot 'm6_live_smoke.py'
$runtime = Join-Path $workspace 'build\m6-runtime'
$log = Join-Path $workspace 'logs\m6-live-tamper.ndjson'
$progress = Join-Path $workspace 'progress.md'
foreach ($case in $Cases) {
    $output = & $python $script --runtime-root $runtime --tamper $case 2>&1
    $exitCode = $LASTEXITCODE
    $record = [pscustomobject]@{
        case = $case
        exit_code = $exitCode
        output = ($output | Out-String).Trim()
        completed_utc = (Get-Date).ToUniversalTime().ToString('o')
    }
    $record | ConvertTo-Json -Compress | Add-Content -LiteralPath $log -Encoding utf8
    if ($exitCode -ne 0) {
        Add-Content -LiteralPath $progress -Encoding utf8 -Value "`n- Live tamper case ``$case`` failed unexpectedly; inspect ``logs/m6-live-tamper.ndjson``. Do not close M6."
        throw "M6 live tamper case $case failed: $($record.output)"
    }
    Add-Content -LiteralPath $progress -Encoding utf8 -Value "`n- Live tamper case ``$case`` was rejected and its Sandbox stopped (see ``logs/m6-live-tamper.ndjson``)."
    Write-Output "PASS $case"
}
