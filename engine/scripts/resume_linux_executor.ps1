$ErrorActionPreference = 'Stop'
$workspacePath = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$record = [ordered]@{ captured_at = [DateTimeOffset]::UtcNow.ToString('o'); status = 'starting' }
try {
    $vm = Get-VM -Id '55bb758d-380f-416a-9245-8494931a4495'
    if ($vm.Name -ne 'LocalForge-Ubuntu-Executor') { throw 'Unexpected VM name' }
    $disks = @(Get-VMHardDiskDrive -VM $vm)
    $expectedDisk = Join-Path $workspacePath 'build\linux-vm\ubuntu-executor.vhdx'
    if ($disks.Count -ne 1 -or $disks[0].Path -ne $expectedDisk) { throw 'Unexpected VM disk' }
    $record.previous_state = $vm.State.ToString()
    if ($vm.State -eq 'Off' -or $vm.State -eq 'Saved') { Start-VM -VM $vm | Out-Null }
    $vm = Get-VM -Id $vm.Id
    $record.vm = $vm | Select-Object Name,Id,State,Status
    if ($vm.State -ne 'Running') { throw 'VM is not running' }
    $record.status = 'running'
} catch { $record.status = 'failed'; $record.error = $_.Exception.Message }
$record | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $workspacePath 'logs/m11-v27-vm-resume-20261026.json') -Encoding utf8
if ($record.status -eq 'failed') { exit 1 }
