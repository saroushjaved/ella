# Resume only the previously provisioned, identity-bound LocalForge executor.
$ErrorActionPreference = 'Stop'
$workspacePath = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$reportPath = Join-Path $workspacePath 'logs/m11-v46-vm-resume-after-interruption-20261104.json'
$record = [ordered]@{ started_at = [DateTimeOffset]::UtcNow.ToString('o'); status = 'starting' }
try {
    $identity = Get-Content -Raw -LiteralPath (Join-Path $workspacePath 'build/linux-vm/runtime/identity.json') | ConvertFrom-Json
    $vm = Get-VM -Id ([Guid]$identity.vm_id)
    if ($vm.Name -ne 'LocalForge-Ubuntu-Executor') { throw 'VM name differs from approved executor.' }
    $record.before = $vm | Select-Object Name, Id, State, Status
    $record.adapters = @(Get-VMNetworkAdapter -VM $vm | Select-Object Name, SwitchName, MacAddress, IPAddresses)
    $record.host_addresses = @(Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -like '192.168.241.*' } | Select-Object InterfaceAlias, IPAddress, PrefixLength)
    if ($vm.State -eq 'Off' -or $vm.State -eq 'Saved') {
        Start-VM -VM $vm | Out-Null
        $record.action = 'started_existing_vm'
    } elseif ($vm.State -eq 'Running') {
        $record.action = 'already_running'
    } else { throw ('VM requires inspection in state ' + $vm.State) }
    $record.after = Get-VM -Id $vm.Id | Select-Object Name, Id, State, Status
    $record.status = 'passed'
} catch { $record.status = 'failed'; $record.error = $_.Exception.Message }
$record.finished_at = [DateTimeOffset]::UtcNow.ToString('o')
$record | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $reportPath -Encoding utf8
if ($record.status -eq 'failed') { exit 1 }



