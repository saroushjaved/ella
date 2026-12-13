# Administrator-only prerequisite installer. Enables Hyper-V and never reboots.
$ErrorActionPreference = 'Stop'
$workspacePath = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$reportPath = Join-Path $workspacePath 'logs/m11-linux-hyperv-feature-20261026.json'
$record = [ordered]@{
    schema_version = 1
    started_at = [DateTimeOffset]::UtcNow.ToString('o')
    feature_name = 'Microsoft-Hyper-V-All'
    status = 'starting'
    restart_needed = $false
    reboot_performed = $false
    security_policies_changed = $false
}
try {
    $principal = [Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'Hyper-V enablement requires a Windows administrator token.'
    }
    $systemInfo = Get-CimInstance -ClassName Win32_ComputerSystem
    $processorInfo = @(Get-CimInstance -ClassName Win32_Processor)
    $osInfo = Get-CimInstance -ClassName Win32_OperatingSystem
    if ([int]$osInfo.BuildNumber -lt 22000 -or $osInfo.Caption -notmatch 'Windows 11 (Pro|Enterprise|Education)') {
        throw 'The approved VM requires a supported Windows 11 Hyper-V edition.'
    }
    if ($systemInfo.TotalPhysicalMemory -lt 16GB) { throw 'Insufficient host memory for the approved VM budget.' }
    # An active hypervisor can obscure SLAT capability in WMI. Only reject an
    # inactive host when firmware virtualization or SLAT is actually absent.
    if (-not $systemInfo.HypervisorPresent) {
        if (@($processorInfo | Where-Object { -not $_.VirtualizationFirmwareEnabled -or -not $_.SecondLevelAddressTranslationExtensions }).Count) {
            throw 'Firmware virtualization and SLAT prerequisites are not satisfied.'
        }
    }
    $record.hypervisor_present = [bool]$systemInfo.HypervisorPresent
    $record.processor_observations = @($processorInfo | Select-Object Name,VirtualizationFirmwareEnabled,SecondLevelAddressTranslationExtensions)
    $before = Get-WindowsOptionalFeature -Online -FeatureName $record.feature_name
    $record.before = $before.State.ToString()
    if ($before.State -eq 'EnablePending') {
        $record.restart_needed = $true
    } elseif ($before.State -ne 'Enabled') {
        $enabled = Enable-WindowsOptionalFeature -Online -FeatureName $record.feature_name -All -NoRestart
        $record.restart_needed = [bool]$enabled.RestartNeeded
    }
    $after = Get-WindowsOptionalFeature -Online -FeatureName $record.feature_name
    $record.after = $after.State.ToString()
    if ($after.State -notin @('Enabled','EnablePending')) { throw 'Hyper-V did not reach an enabled/pending state.' }
    $record.status = if ($record.restart_needed -or $after.State -eq 'EnablePending') { 'restart_required' } else { 'enabled' }
} catch {
    $record.status = 'failed'
    $record.error = $_.Exception.Message
} finally {
    $record.finished_at = [DateTimeOffset]::UtcNow.ToString('o')
    $record | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $reportPath -Encoding utf8
}
if ($record.status -eq 'failed') { exit 1 }
