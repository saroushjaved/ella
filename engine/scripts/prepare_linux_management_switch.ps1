# Bounded creation of the approved management network. No existing NIC changes.
$ErrorActionPreference = 'Stop'
$workspacePath = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$record = [ordered]@{ captured_at = [DateTimeOffset]::UtcNow.ToString('o'); status = 'starting' }
$switchName = 'LocalForge-Executor'
try {
    if (Get-VMSwitch -Name $switchName -ErrorAction SilentlyContinue) { throw 'Named switch exists; inspect ownership before resuming.' }
    # Internal-switch creation failed in automatic DYNAMIC host-port allocation.
    # Separate switch creation from host-port creation with an explicit LF MAC.
    $switch = New-VMSwitch -Name $switchName -SwitchType Private -Notes 'LocalForge linux-docker-v1 management'
    $record.switch_id = $switch.Id.ToString()
    Add-VMNetworkAdapter -ManagementOS -SwitchName $switchName -Name $switchName -StaticMacAddress '00155D7A2401'
    $record.status = 'host_port_created'
    $record.switch = Get-VMSwitch -Name $switchName | Select-Object Name,Id,SwitchType
    $record.adapters = @(Get-VMNetworkAdapter -ManagementOS | Where-Object { $_.SwitchId -eq $switch.Id } | Select-Object Name,SwitchName,MacAddress)
} catch { $record.status = 'failed'; $record.error = $_.Exception.Message }
$record | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $workspacePath 'logs/m11-linux-management-switch-20261026.json') -Encoding utf8
if ($record.status -eq 'failed') { exit 1 }
