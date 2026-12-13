$ErrorActionPreference = 'Stop'
$workspacePath = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$record = [ordered]@{ captured_at = [DateTimeOffset]::UtcNow.ToString('o') }
$record.vms = @(Get-VM | Select-Object Name,Id,State)
$record.switches = @(Get-VMSwitch | Select-Object Name,Id,SwitchType)
$record.adapters = @(Get-NetAdapter -IncludeHidden | Select-Object Name,InterfaceDescription,InterfaceGuid,Status,ifIndex)
$record.hyperv_devices = @(Get-PnpDevice -Class Net | Where-Object { $_.FriendlyName -like '*Hyper-V*' -or $_.FriendlyName -like '*LocalForge*' } | Select-Object Status,FriendlyName,InstanceId)
$record.errors = @(Get-WinEvent -FilterHashtable @{LogName='Microsoft-Windows-Hyper-V-VmSwitch-Operational'; StartTime=(Get-Date).AddHours(-1); Level=2,3} -MaxEvents 12 -ErrorAction SilentlyContinue | Select-Object TimeCreated,Id,Message)
$record | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $workspacePath 'logs/m11-linux-network-inspection-20261026.json') -Encoding utf8
