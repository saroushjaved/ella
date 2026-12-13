$ErrorActionPreference = 'Stop'
$workspacePath = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$reportPath = Join-Path $workspacePath 'logs/m11-linux-hyperv-readiness-20261026.json'
$record = [ordered]@{ schema_version = 1; captured_at = [DateTimeOffset]::UtcNow.ToString('o'); status = 'starting' }
try {
    $record.last_boot = (Get-CimInstance Win32_OperatingSystem).LastBootUpTime.ToUniversalTime().ToString('o')
    $record.feature_state = (Get-WindowsOptionalFeature -Online -FeatureName Microsoft-Hyper-V-All).State.ToString()
    $record.vms = @(Get-VM | Select-Object Name,Id,State)
    $record.switches = @(Get-VMSwitch | Select-Object Name,Id,SwitchType)
    $record.routes = @(Get-NetRoute -AddressFamily IPv4 | Select-Object DestinationPrefix,InterfaceAlias)
    $record.status = 'ready'
} catch { $record.status = 'failed'; $record.error = $_.Exception.Message }
$record | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $reportPath -Encoding utf8
if ($record.status -eq 'failed') { exit 1 }
