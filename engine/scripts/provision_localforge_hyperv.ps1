# Administrator-only VM provisioning. Never reboots or removes existing resources.
param([switch]$ResumePreparedSwitch)
$ErrorActionPreference = 'Stop'
$workspacePath = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$vmRoot = Join-Path $workspacePath 'build/linux-vm'
$reportPath = Join-Path $workspacePath 'logs/m11-linux-vm-provisioning-20261026.json'
$vmName = 'LocalForge-Ubuntu-Executor'
$switchName = 'LocalForge-Executor'
$record = [ordered]@{ schema_version = 1; started_at = [DateTimeOffset]::UtcNow.ToString('o'); status = 'starting' }
try {
    $principal = [Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Administrator token required.' }
    if ((Get-WindowsOptionalFeature -Online -FeatureName Microsoft-Hyper-V-All).State -ne 'Enabled') { throw 'Hyper-V is not enabled.' }
    if (Get-VM -Name $vmName -ErrorAction SilentlyContinue) { throw 'Named VM already exists; inspect retained ownership before resuming.' }
    $switch = Get-VMSwitch -Name $switchName -ErrorAction SilentlyContinue
    if ($switch) {
        if (-not $ResumePreparedSwitch) { throw 'Named switch already exists; inspect retained ownership before resuming.' }
        $networkRecord = Get-Content -Raw -LiteralPath (Join-Path $workspacePath 'logs/m11-linux-management-switch-20261026.json') | ConvertFrom-Json
        $hostPorts = @(Get-VMNetworkAdapter -ManagementOS | Where-Object { $_.SwitchId -eq $switch.Id })
        if ($networkRecord.status -ne 'host_port_created' -or $switch.Id.ToString() -ne $networkRecord.switch_id -or
            $switch.Notes -ne 'LocalForge linux-docker-v1 management' -or $hostPorts.Count -ne 1 -or
            $hostPorts[0].MacAddress -ne '00155D7A2401' -or @(Get-VM | Get-VMNetworkAdapter | Where-Object { $_.SwitchId -eq $switch.Id }).Count -ne 0) {
            throw 'Prepared management switch ownership does not match.'
        }
    } elseif ($ResumePreparedSwitch) { throw 'Prepared management switch is absent.' }
    $existingAddresses = @(Get-NetIPAddress -AddressFamily IPv4)
    foreach ($address in $existingAddresses) {
        $octets = [Net.IPAddress]::Parse($address.IPAddress).GetAddressBytes()
        # Refuse any occupied route containing the proposed /30, except the
        # ordinary default route. Do not change existing routes or adapters.
        $candidate = [Net.IPAddress]::Parse('192.168.241.1').GetAddressBytes()
        $prefix = [int]$address.PrefixLength
        $matches = $true
        for ($bit = 0; $bit -lt $prefix; $bit++) {
            $index = [int][Math]::Floor($bit / 8)
            $mask = 1 -shl (7 - ($bit % 8))
            if (($octets[$index] -band $mask) -ne ($candidate[$index] -band $mask)) { $matches = $false; break }
        }
        if ($matches -and $prefix -gt 0) { throw 'Management subnet overlaps an existing interface.' }
    }
    $defaultSwitch = Get-VMSwitch -Name 'Default Switch' -ErrorAction Stop
    $provenance = Get-Content -Raw -LiteralPath (Join-Path $vmRoot 'image-provenance.json') | ConvertFrom-Json
    $basePath = Join-Path $vmRoot 'ubuntu-base.vhdx'
    if ((Get-FileHash -LiteralPath $basePath -Algorithm SHA256).Hash.ToLowerInvariant() -ne $provenance.base_disk_sha256) { throw 'Prepared Ubuntu disk changed.' }
    $unsupportedAttributes = [IO.FileAttributes]::SparseFile -bor [IO.FileAttributes]::Compressed -bor [IO.FileAttributes]::Encrypted
    if ((Get-Item -LiteralPath $basePath).Attributes -band $unsupportedAttributes) { throw 'Prepared VHDX must be non-sparse, uncompressed and unencrypted on the host filesystem.' }
    $seedManifest = Get-Content -Raw -LiteralPath (Join-Path $vmRoot 'seed-manifest.json') | ConvertFrom-Json
    foreach ($entry in $seedManifest.files.PSObject.Properties) {
        $artifact = [IO.Path]::GetFullPath((Join-Path $workspacePath $entry.Name))
        if (-not $artifact.StartsWith($vmRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) { throw 'Seed artifact escapes VM root.' }
        if ((Get-FileHash -LiteralPath $artifact -Algorithm SHA256).Hash.ToLowerInvariant() -ne $entry.Value) { throw 'Prepared seed changed.' }
    }
    $osDisk = Join-Path $vmRoot 'ubuntu-executor.vhdx'
    $seedDisk = Join-Path $vmRoot 'cidata.vhdx'
    if ((Test-Path -LiteralPath $osDisk) -or (Test-Path -LiteralPath $seedDisk)) { throw 'Retained VM disks already exist.' }
    Convert-VHD -Path $basePath -DestinationPath $osDisk -VHDType Dynamic
    Resize-VHD -Path $osDisk -SizeBytes 80GB
    if (-not $switch) {
        $switch = New-VMSwitch -Name $switchName -SwitchType Private -Notes 'LocalForge linux-docker-v1 management'
        Add-VMNetworkAdapter -ManagementOS -SwitchName $switchName -Name $switchName -StaticMacAddress '00155D7A2401'
    }
    $record.switch_id = $switch.Id.ToString()
    $hostAdapter = Get-NetAdapter -Name ('vEthernet (' + $switchName + ')')
    New-NetIPAddress -InterfaceIndex $hostAdapter.ifIndex -IPAddress '192.168.241.1' -PrefixLength 30 | Out-Null
    $vm = New-VM -Name $vmName -Generation 2 -MemoryStartupBytes 8GB -VHDPath $osDisk -Path $vmRoot -SwitchName $switchName
    $record.vm_id = $vm.Id.ToString()
    Set-VM -VM $vm -ProcessorCount 4 -StaticMemory -AutomaticStartAction Nothing -AutomaticStopAction ShutDown -CheckpointType Disabled -Notes ('LocalForge linux-docker-v1 ' + $vm.Id)
    Set-VMFirmware -VM $vm -EnableSecureBoot On -SecureBootTemplate MicrosoftUEFICertificateAuthority
    Get-VMNetworkAdapter -VM $vm | Rename-VMNetworkAdapter -NewName Management
    Get-VMNetworkAdapter -VM $vm -Name Management | Set-VMNetworkAdapter -StaticMacAddress '00155D7A2402' -MacAddressSpoofing Off -DhcpGuard On -RouterGuard On
    Add-VMNetworkAdapter -VM $vm -Name Provisioning -SwitchName $defaultSwitch.Name -StaticMacAddress '00155D7A2403'
    New-VHD -Path $seedDisk -SizeBytes 64MB -Dynamic | Out-Null
    $mounted = Mount-VHD -Path $seedDisk -Passthru
    try {
        $disk = $mounted | Get-Disk
        $disk | Initialize-Disk -PartitionStyle MBR
        $partition = $disk | New-Partition -UseMaximumSize -AssignDriveLetter
        $partition | Format-Volume -FileSystem FAT -NewFileSystemLabel cidata -Confirm:$false | Out-Null
        $driveRoot = $partition.DriveLetter.ToString() + ':\'
        $userData = (Get-Content -Raw -LiteralPath (Join-Path $vmRoot 'seed/user-data.template')).Replace('__VM_ID__', $vm.Id.ToString())
        [IO.File]::WriteAllText((Join-Path $driveRoot 'user-data'), $userData, [Text.UTF8Encoding]::new($false))
        Copy-Item -LiteralPath (Join-Path $vmRoot 'seed/meta-data') -Destination (Join-Path $driveRoot 'meta-data')
        Copy-Item -LiteralPath (Join-Path $vmRoot 'seed/network-config') -Destination (Join-Path $driveRoot 'network-config')
    } finally { Dismount-VHD -Path $seedDisk }
    Add-VMHardDiskDrive -VM $vm -ControllerType SCSI -Path $seedDisk
    $record.status = 'created'
    $record.management_address = '192.168.241.2'
    $record.provisioning_adapter_connected = $true
    $record.seed_attached = $true
    $record.base_disk_sha256 = $provenance.base_disk_sha256
    Start-VM -VM $vm | Out-Null
    $record.status = 'booting'
    $record | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $reportPath -Encoding utf8
    # A single administrator session owns initial provisioning and detachment.
    # The pinned LF administrator key is used only for these trusted setup reads.
    & (Join-Path $workspacePath '.venv/Scripts/python.exe') (Join-Path $workspacePath 'scripts/collect_linux_vm.py') --vm-id $vm.Id.ToString() *> (Join-Path $workspacePath 'logs/m11-linux-guest-collection-20261026.log')
    if ($LASTEXITCODE -ne 0) { throw 'Guest provisioning did not complete; retain VM and read collection/bootstrap diagnostics.' }
    Get-VMHardDiskDrive -VM $vm | Where-Object { $_.Path -eq $seedDisk } | Remove-VMHardDiskDrive
    Remove-VMNetworkAdapter -VM $vm -Name Provisioning
    $record.provisioning_adapter_connected = $false
    $record.seed_attached = $false
    $record.status = 'provisioned_unqualified'
} catch { $record.status = 'failed'; $record.error = $_.Exception.Message }
finally {
    $record.finished_at = [DateTimeOffset]::UtcNow.ToString('o')
    $record | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $reportPath -Encoding utf8
    $attemptPath = Join-Path $workspacePath ('logs/m11-linux-vm-provisioning-' + [DateTimeOffset]::UtcNow.ToString('yyyyMMdd-HHmmss') + '.json')
    $record | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $attemptPath -Encoding utf8
}
if ($record.status -eq 'failed') { exit 1 }
