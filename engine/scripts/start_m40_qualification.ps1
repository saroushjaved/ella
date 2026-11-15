# Resume the bounded, journaled local qualification independently of the chat.
param([ValidateSet('build/m40candidate1','build/m40candidate2')][string]$Root = 'build/m40candidate1')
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
if ($LASTEXITCODE -ne 0 -or $sourceHash.Trim() -ne 'e87c373cb1c711dd241a1d9771cf80ae5777bd7330b690ef850fa9757a3598bf') {
    throw 'Qualified implementation changed; do not resume this cohort.'
}
$stamp = [DateTimeOffset]::UtcNow.ToString('yyyyMMddTHHmmssfffZ')
$stdoutPath = Join-Path $workspacePath "logs/m11-v40-resumed-$stamp.log"
$stderrPath = Join-Path $workspacePath "logs/m11-v40-resumed-$stamp.err.log"
$workerArguments = @('scripts/qualify_m39_repetitions.py','--root',$Root,
    '--operations-evidence','build/m40op1/qualification.json','--timeout-seconds','7200')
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
