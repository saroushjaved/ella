param([switch]$Cleanup)
$ErrorActionPreference = 'Stop'
$workspace = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$evidence = Join-Path $workspace 'logs/m11-v46-url2-20261105T202601Z'
$root = Join-Path $workspace 'build/m46u2'
$runner = Join-Path $workspace 'scripts/qualify_m46_url2.py'
$records = @()
foreach ($name in @('launch-process.json', 'process.json')) {
    $path = Join-Path $evidence $name
    if (Test-Path -LiteralPath $path) { $records += Get-Content -Raw -LiteralPath $path | ConvertFrom-Json }
}
$candidates = @(Get-CimInstance Win32_Process -Filter "Name = 'python.exe' OR Name = 'llama-server.exe'")
$observed = @(
    foreach ($candidate in $candidates) {
        if (($candidate.Name -eq 'llama-server.exe' -and
            $candidate.CommandLine -like "*$root\*\model-server\llama-key-*") -or
            ($candidate.Name -eq 'python.exe' -and $candidate.CommandLine -like "*$runner*")) {
            $matchesIdentity = $false
            foreach ($record in $records) {
                $recordPid = if ($record.pid) { $record.pid } else { $record.launch_pid }
                if ($candidate.ProcessId -ne $recordPid -or $candidate.CommandLine -cne $record.command) { continue }
                $delta = $candidate.CreationDate.ToUniversalTime() - [DateTimeOffset]::Parse($record.process_creation_utc).UtcDateTime
                if ([Math]::Abs($delta.TotalMilliseconds) -lt 5 -and $candidate.ExecutablePath -eq $record.executable) {
                    $matchesIdentity = $true
                }
            }
            [ordered]@{
                pid = $candidate.ProcessId
                parent_pid = $candidate.ParentProcessId
                creation_utc = $candidate.CreationDate.ToUniversalTime().ToString('o')
                executable = $candidate.ExecutablePath
                command = $candidate.CommandLine
                matches_runner_identity = $matchesIdentity
            }
        }
    }
)
$result = [ordered]@{ observed_utc = [DateTimeOffset]::UtcNow.ToString('o'); owned_processes = $observed }
if ($Cleanup) {
    $path = Join-Path $evidence 'cleanup-processes.json'
} else {
    $path = Join-Path $evidence ('owner-' + [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffZ') + '.json')
}
$json = $result | ConvertTo-Json -Depth 6
$stream = [IO.File]::Open($path, [IO.FileMode]::CreateNew)
try {
    $writer = [IO.StreamWriter]::new($stream)
    $writer.WriteLine($json)
    $writer.Flush()
} finally { $stream.Dispose() }
$json
