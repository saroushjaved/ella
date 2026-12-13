[CmdletBinding()]
param([switch]$VerifyOnly)
$ErrorActionPreference = 'Stop'
$directory = Join-Path (Split-Path -Parent $PSScriptRoot) 'tools/local-ai'
if (!$VerifyOnly) {
    New-Item -ItemType Directory -Force -Path $directory | Out-Null
}

function Confirm-QwenArtifact {
    param([string]$Name, [string]$Url, [string]$Sha256)
    $target = Join-Path $directory $Name
    if (!(Test-Path -LiteralPath $target -PathType Leaf)) {
        if ($VerifyOnly) { throw "Missing $Name" }
        $partial = "$target.part"
        & curl.exe -fSL --retry 4 --continue-at - --output $partial $Url
        if ($LASTEXITCODE -ne 0) { throw "Download interrupted for $Name. Run setup again to resume." }
        if ((Get-FileHash -LiteralPath $partial -Algorithm SHA256).Hash -ne $Sha256) {
            throw "Checksum mismatch for $Name. A fresh download is required."
        }
        Move-Item -LiteralPath $partial -Destination $target
    } elseif ((Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash -ne $Sha256) {
        throw "Installed artifact failed verification: $Name"
    }
    Write-Output "Verified $Name"
}

$archive = 'llama-b13171-bin-win-vulkan-x64.zip'
$weights = 'Qwen3.5-9B-Q4_K_M.gguf'
Confirm-QwenArtifact $archive "https://github.com/ggml-org/llama.cpp/releases/download/b13171/$archive" '71436f810fce3195ce5f90603184cc14da31f5401c60d1624ef8c723ff74a0cd'
Confirm-QwenArtifact $weights "https://huggingface.co/unsloth/Qwen3.5-9B-GGUF/resolve/3885219b6810b007914f3a7950a8d1b469d598a5/$weights" '03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8'
$runtime = Join-Path $directory 'b13171'
$server = Join-Path $runtime 'llama-server.exe'
if (!$VerifyOnly -and !(Test-Path -LiteralPath $server -PathType Leaf)) {
    Expand-Archive -LiteralPath (Join-Path $directory $archive) -DestinationPath $runtime -Force
}
if ((Get-FileHash -LiteralPath $server -Algorithm SHA256).Hash -ne '8f3d4c007ce18d85ceb1258030510c4270a4a6d4cc6273a29ac348d4a580f9a9') {
    throw 'The Qwen server failed verification.'
}
Write-Output 'Verified the local Qwen server.'
