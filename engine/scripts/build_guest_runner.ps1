param(
    [string]$Dotnet = "",
    [string]$OutputDirectory = ""
)

$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if (-not $Dotnet) { $Dotnet = Join-Path $root ".tools\dotnet\dotnet.exe" }
if (-not $OutputDirectory) { $OutputDirectory = Join-Path $root "build\guest-runner" }
$project = Join-Path $root "src\localforge\sandbox\guest_runner\LocalForge.GuestRunner.csproj"
if (-not (Test-Path -LiteralPath $Dotnet -PathType Leaf)) {
    throw "A .NET 8 SDK executable is required: $Dotnet"
}
$env:DOTNET_CLI_TELEMETRY_OPTOUT = "1"
& $Dotnet publish $project -c Release -o $OutputDirectory --nologo
if ($LASTEXITCODE -ne 0) { throw "Guest runner publish failed: $LASTEXITCODE" }
$runner = Join-Path $OutputDirectory "LocalForge.GuestRunner.exe"
if (-not (Test-Path -LiteralPath $runner -PathType Leaf)) {
    throw "Guest runner executable was not produced"
}
$hash = (Get-FileHash -LiteralPath $runner -Algorithm SHA256).Hash.ToLowerInvariant()
Set-Content -LiteralPath (Join-Path $OutputDirectory "runner.sha256") -Value $hash -NoNewline
Write-Output "runner=$runner"
Write-Output "sha256=$hash"
