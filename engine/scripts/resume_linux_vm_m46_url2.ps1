# Run from an elevated Windows PowerShell to inspect and start the pinned VM.
$ErrorActionPreference = 'Stop'
$workspace = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$evidence = Join-Path $workspace 'logs/m11-v46-url2-20261105T202601Z'
$report = Join-Path $evidence ('vm-resume-' + [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssZ') + '.json')
$file = [IO.File]::Open($report, [IO.FileMode]::CreateNew)
$writer = [IO.StreamWriter]::new($file)
$record = [ordered]@{ started_at = [DateTimeOffset]::UtcNow.ToString('o'); status = 'starting' }
try {
    $vmId = [Guid]'55bb758d-380f-416a-9245-8494931a4495'
    $identity = Get-Content -Raw -LiteralPath (Join-Path $workspace 'build/linux-vm/runtime/identity.json') | ConvertFrom-Json
    if ([Guid]$identity.vm_id -ne $vmId) { throw 'Installed VM identity differs from the pinned GUID.' }
    $vm = Get-VM -Id $vmId
    if ($vm.Name -cne 'LocalForge-Ubuntu-Executor') { throw 'VM name differs from the pinned executor.' }
    $record.before = $vm | Select-Object Name, Id, State, Status
    $adapters = @(Get-VMNetworkAdapter -VM $vm)
    $record.adapters = @($adapters | Select-Object Name, SwitchName, MacAddress, IPAddresses)
    if ($adapters.Count -ne 1 -or $adapters[0].Name -cne 'Management' -or
        $adapters[0].SwitchName -cne 'LocalForge-Executor' -or $adapters[0].MacAddress -ne '00155D7A2402') {
        throw 'VM adapter differs from the retained pinned network.'
    }
    $record.host_addresses = @(Get-NetIPAddress -AddressFamily IPv4 |
        Where-Object { $_.InterfaceAlias -eq 'vEthernet (LocalForge-Executor)' } |
        Select-Object InterfaceAlias, IPAddress, PrefixLength)
    if ($vm.State -eq 'Off') {
        Start-VM -VM $vm | Out-Null
        $record.action = 'started_existing_vm'
    } elseif ($vm.State -eq 'Running') {
        $record.action = 'already_running'
    } else { throw ('VM requires inspection in state ' + $vm.State) }
    $record.after = Get-VM -Id $vmId | Select-Object Name, Id, State, Status
    $record.status = 'passed'
} catch {
    $record.status = 'failed'
    $record.error = $_.Exception.Message
} finally {
    $record.finished_at = [DateTimeOffset]::UtcNow.ToString('o')
    try {
        $writer.WriteLine(($record | ConvertTo-Json -Depth 6))
        $writer.Flush()
        $file.Flush($true)
    } finally { $writer.Dispose() }
}
Write-Output $report
$record | ConvertTo-Json -Depth 6
if ($record.status -ne 'passed') { exit 1 }
