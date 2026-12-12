# Canonical Windows sidecar build (cross-build parameters from AGENTS.md).
# The Linux wrapper is tools/dwg_extract/build-windows.sh; this file is for
# a Windows host with the same pinned Rust/Zig/MinGW toolchains.
param(
    [string]$Target = 'x86_64-pc-windows-gnu',
    [string]$Out = 'tools\dwg_extract\bin\dds-dwg-extract.exe'
)
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$Env:RUSTUP_HOME = Join-Path $Root '.rustup'
$Env:CARGO_HOME = Join-Path $Root '.cargo-home'
$Env:CARGO_TARGET_DIR = Join-Path $Root '.cargo-target'
$Env:ZIG_GLOBAL_CACHE_DIR = Join-Path $Root '.zig-cache'
$Env:ZIG_LOCAL_CACHE_DIR = Join-Path $Root '.zig-cache'
$Env:PATH = (Join-Path $Root '.toolchains\bin') + ';' + $Env:PATH
$Env:CARGO_TARGET_X86_64_PC_WINDOWS_GNU_LINKER = Join-Path $Root '.toolchains\zigcc-windows.sh'
& rustup target add $Target
if ($LASTEXITCODE -ne 0) { throw 'rustup target add failed' }
& cargo build --locked --manifest-path (Join-Path $Root 'tools\dwg_extract\Cargo.toml') --release --target $Target
if ($LASTEXITCODE -ne 0) { throw 'cargo build failed' }
$name = 'dds-dwg-extract.exe'
$built = Join-Path $Env:CARGO_TARGET_DIR (Join-Path $Target ("release\" + $name))
if (-not (Test-Path -LiteralPath $built -PathType Leaf)) { throw "binary not found: $built" }
$targetPath = if ([IO.Path]::IsPathRooted($Out)) { $Out } else { Join-Path $Root $Out }
New-Item -ItemType Directory -Path (Split-Path -Parent $targetPath) -Force | Out-Null
Copy-Item -LiteralPath $built -Destination $targetPath -Force
Write-Host ("wrote {0}" -f $targetPath)
Get-FileHash -LiteralPath $targetPath -Algorithm SHA256
