# Run only in an elevated Windows PowerShell process. Does not reboot.
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$log = Join-Path $root 'logs\m6-sandbox-feature.json'
$featureName = 'Containers-DisposableClientVM'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = [Security.Principal.WindowsPrincipal]::new($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Windows Sandbox feature change requires an elevated administrator token.'
}
$before = Get-WindowsOptionalFeature -Online -FeatureName $featureName
$restartNeeded = $false
if ($before.State -ne 'Enabled') {
    $result = Enable-WindowsOptionalFeature -Online -FeatureName $featureName -All -NoRestart
    $restartNeeded = [bool]$result.RestartNeeded
}
$after = Get-WindowsOptionalFeature -Online -FeatureName $featureName
$record = [ordered]@{
    feature_name = $featureName
    captured_at = [DateTimeOffset]::UtcNow.ToString('o')
    before = $before.State.ToString()
    after = $after.State.ToString()
    restart_needed = $restartNeeded
    reboot_performed = $false
}
$record | ConvertTo-Json -Depth 3 | Set-Content -LiteralPath $log -Encoding UTF8
$record | ConvertTo-Json -Depth 3
