param(
    [string]$Target = 'x86_64-pc-windows-msvc',
    [string]$Out = 'tools\dwg_extract\bin\dds-dwg-extract.exe'
)
$ErrorActionPreference = 'Stop'
rustup target add $Target
cargo build --manifest-path tools\dwg_extract\Cargo.toml --release --target $Target
$name = if ($Target -like '*windows*') { 'dds-dwg-extract.exe' } else { 'dds-dwg-extract' }
$built = Join-Path (Join-Path 'target' $Target) "release\$name"
if (-not (Test-Path $built)) { throw "binary not found: $built" }
New-Item -ItemType Directory -Path (Split-Path $Out) -Force | Out-Null
Copy-Item $built $Out -Force
Write-Host "wrote $Out"
