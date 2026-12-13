# Resume the bounded, journaled local qualification independently of the chat.
param([ValidateSet('build/m44candidate1')][string]$Root = 'build/m44candidate1')
$ErrorActionPreference = 'Stop'
$workspacePath = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
Set-Location -LiteralPath $workspacePath
$pythonPath = Join-Path $workspacePath '.venv/Scripts/python.exe'
$trialRoot = Join-Path $workspacePath $Root
New-Item -ItemType Directory -Path $trialRoot -Force | Out-Null
$processRecord = Join-Path $trialRoot 'qualification-process.json'
if (Test-Path -LiteralPath $processRecord) {
    $prior = Get-Content -Raw -LiteralPath $processRecord | ConvertFrom-Json
    $existing = Get-Process -Id $prior.pid -ErrorAction SilentlyContinue
    if ($existing) { throw 'Prior recorded process still exists; inspect it before launching another owner.' }
}
$sourceHash = & $pythonPath -c 'from localforge.benchmarks.harness import implementation_hash; print(implementation_hash())'
if ($LASTEXITCODE -ne 0 -or $sourceHash.Trim() -ne '4efd2170bc9929856d93f955154e249a983326200fd2526a3e224968683e382a') {
    throw 'Qualified implementation changed; do not resume this cohort.'
}
$stamp = [DateTimeOffset]::UtcNow.ToString('yyyyMMddTHHmmssfffZ')
$stdoutPath = Join-Path $workspacePath "logs/m11-v44-local-$stamp.log"
$stderrPath = Join-Path $workspacePath "logs/m11-v44-local-$stamp.err.log"
$workerArguments = @('scripts/qualify_m39_repetitions.py','--root',$Root,
    '--operations-evidence','build/m44op1/qualification.json','--timeout-seconds','7200')
$workerProcess = Start-Process -FilePath $pythonPath -WorkingDirectory $workspacePath -WindowStyle Hidden `
    -ArgumentList $workerArguments `
    -RedirectStandardOutput $stdoutPath -RedirectStandardError $stderrPath -PassThru
[ordered]@{
    pid = $workerProcess.Id
    started_at = [DateTimeOffset]::UtcNow.ToString('o')
    source_sha256 = $sourceHash.Trim()
    root = $Root
    stdout = $stdoutPath
    stderr = $stderrPath
    timeout_seconds = 7200
    local_completions_per_project = 512
    cloud_calls_authorized = $false
} | ConvertTo-Json | Set-Content -LiteralPath $processRecord -Encoding utf8
Get-Content -LiteralPath $processRecord
