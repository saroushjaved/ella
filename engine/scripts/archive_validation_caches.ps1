# Reversible cleanup of root-level pytest/Ruff caches only; evidence roots stay put.
$ErrorActionPreference = 'Stop'
$workspacePath = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$archivePath = [IO.Path]::GetFullPath((Join-Path $workspacePath 'build\cache-archive-20261027'))
if (-not $archivePath.StartsWith($workspacePath + '\', [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Archive escaped workspace'
}
if (Test-Path -LiteralPath $archivePath) { throw 'Archive already exists; inspect before retrying' }
$names = @('.pytest_cache', '.ruff_cache', 'pytest-cache-files-6o4x0m4r',
    'pytest-cache-files-duvrfhnx', 'pytest-cache-files-ru4gdptj')
$entries = @()
foreach ($name in $names) {
    $sourcePath = Join-Path $workspacePath $name
    if (-not (Test-Path -LiteralPath $sourcePath)) { continue }
    $resolved = (Resolve-Path -LiteralPath $sourcePath).Path
    if ([IO.Path]::GetDirectoryName($resolved) -ne $workspacePath) { throw 'Unexpected source parent' }
    $allItems = @((Get-Item -LiteralPath $resolved -Force)) + @(Get-ChildItem -LiteralPath $resolved -Force -Recurse)
    if ($allItems | Where-Object { $_.Attributes -band [IO.FileAttributes]::ReparsePoint }) {
        throw 'Cache contains a reparse point; leave it unchanged'
    }
    $files = @($allItems | Where-Object { -not $_.PSIsContainer } | ForEach-Object {
        [ordered]@{ relative_path = $_.FullName.Substring($resolved.Length + 1);
            bytes = $_.Length; sha256 = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant() }
    })
    $entries += [ordered]@{ source = $resolved; destination = (Join-Path $archivePath $name); files = $files }
}
New-Item -ItemType Directory -Path $archivePath | Out-Null
$manifest = [ordered]@{ captured_at = [DateTimeOffset]::UtcNow.ToString('o'); status = 'prepared'; entries = $entries }
$manifestPath = Join-Path $archivePath 'manifest.json'
$manifest | ConvertTo-Json -Depth 7 | Set-Content -LiteralPath $manifestPath -Encoding utf8
foreach ($entry in $entries) {
    $destination = [IO.Path]::GetFullPath($entry.destination)
    if (-not $destination.StartsWith($archivePath + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Unexpected archive destination'
    }
    Move-Item -LiteralPath $entry.source -Destination $destination
    foreach ($file in $entry.files) {
        $copied = Join-Path $destination $file.relative_path
        if ((Get-FileHash -LiteralPath $copied -Algorithm SHA256).Hash.ToLowerInvariant() -ne $file.sha256) {
            throw 'Archive content verification failed'
        }
    }
}
$manifest.status = 'archived_and_verified'
$manifest | ConvertTo-Json -Depth 7 | Set-Content -LiteralPath $manifestPath -Encoding utf8
[ordered]@{ status = $manifest.status; directories = $entries.Count; manifest = $manifestPath } | ConvertTo-Json
