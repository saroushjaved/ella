# Observe the single launched owner and request a durable stop on identity drift.
$ErrorActionPreference = 'Stop'
$workspace = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$evidence = Join-Path $workspace 'logs/m11-v46-url2-20261105T202601Z'
$python = Join-Path $workspace '.venv/Scripts/python.exe'
$launch = Get-Content -Raw -LiteralPath (Join-Path $evidence 'launch.json') | ConvertFrom-Json
$deadline = [DateTimeOffset]::Parse($launch.deadline_utc)
$absent = 0
$guard = @'
import sys
sys.path.insert(0, 'scripts')
from qualify_m46_url2 import CONFIG, EVIDENCE, OPERATIONS, PROFILE, ROOT, SEALS, SETTINGS, SOURCE
from qualify_m46_url2 import COHORT, TRIAL_KEY, check_hash, read, require
from localforge.benchmarks.harness import LiveExecutor
from localforge.benchmarks.catalog import load_project, manifest_hash
from localforge.config import Settings
from localforge.models.profiles import CANDIDATE_MODEL
e = LiveExecutor(assets_root=ROOT, settings=Settings.from_toml(CONFIG), timeout_seconds=7200)
identity = read(COHORT / 'candidate-identity.json')
require(e.executor_sha256 == SOURCE, f'source drift: {e.executor_sha256}')
require(e.settings_sha256 == SETTINGS, f'settings drift: {e.settings_sha256}')
require(CANDIDATE_MODEL.fingerprint == PROFILE, f'profile drift: {CANDIDATE_MODEL.fingerprint}')
require(manifest_hash(load_project('url_shortener')) == identity['fixture_sha256'], 'fixture drift')
check_hash(OPERATIONS, identity['operational_qualification_sha256'])
for name, pin in SEALS.items():
    check_hash(ROOT / name, pin)
launch = read(EVIDENCE / 'launch.json')
check_hash(ROOT / 'scripts/qualify_m46_url2.py', launch['runner_sha256'])
check_hash(ROOT / 'scripts/launch_m46_url2.ps1', launch['launcher_sha256'])
'@
Set-Location -LiteralPath $workspace
while ($true) {
    $stem = 'monitor-' + [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffZ')
    $identity = & (Join-Path $PSScriptRoot 'inspect_m46_url2_owner.ps1') | ConvertFrom-Json
    $state = & $python -B (Join-Path $PSScriptRoot 'record_m46_url2.py')
    if ($LASTEXITCODE -ne 0) { $state = '{"status":"observation_failed"}' }
    $observation = [ordered]@{
        observed_utc = $identity.observed_utc
        matching_runner_pids = @($identity.owned_processes | Where-Object matches_runner_identity | ForEach-Object pid)
        scoped_process_pids = @($identity.owned_processes | ForEach-Object pid)
        state = $state | ConvertFrom-Json
    }
    $json = $observation | ConvertTo-Json -Depth 9 -Compress
    $file = [IO.File]::Open((Join-Path $evidence "$stem.json"), [IO.FileMode]::CreateNew)
    try {
        $bytes = [Text.Encoding]::UTF8.GetBytes($json)
        $file.Write($bytes, 0, $bytes.Length)
        $file.Flush($true)
    } finally { $file.Dispose() }
    Write-Output $json
    if (Test-Path -LiteralPath (Join-Path $evidence 'runner-exit.json')) { exit 0 }
    if ($observation.matching_runner_pids.Count -eq 0) { $absent++ } else { $absent = 0 }
    if ($absent -ge 2) { throw 'Recorded runner is absent or identity differs. Inspect before any recovery.' }
    $guard | & $python -B - 1> (Join-Path $evidence "$stem.guard.stdout.txt") 2> (Join-Path $evidence "$stem.guard.stderr.txt")
    if ($LASTEXITCODE -ne 0) {
        $stop = Join-Path $evidence 'stop.requested'
        if (-not (Test-Path -LiteralPath $stop)) {
            $file = [IO.File]::Open($stop, [IO.FileMode]::CreateNew)
            try {
                $bytes = [Text.Encoding]::UTF8.GetBytes("identity drift or check failed: $stem")
                $file.Write($bytes, 0, $bytes.Length)
                $file.Flush($true)
            } finally { $file.Dispose() }
        }
        Write-Output "Identity guard failed. Stop requested. See $stem.guard.stderr.txt."
    }
    if ([DateTimeOffset]::UtcNow -gt $deadline.AddMinutes(2)) {
        throw 'Runner has not exited after its absolute deadline. Inspect owned processes and cleanup.'
    }
    Start-Sleep -Seconds 55
}
