<#
.SYNOPSIS
    Clean-install DDS from a verified runtime release archive.

.DESCRIPTION
    Installs DDS into an empty directory.  Unlike
    target_prepare_windows.ps1 this script does not require an existing
    .venv, config.json, database, assets or tools directory.

    The release archive contains only runtime files.  This installer
    creates the writable runtime directories, config.json, the virtual
    environment and the dependency set.

.PARAMETER InstallRoot
    Empty or nonexistent target directory (for example C:\DDS\app).

.PARAMETER ReleaseZip
    dds-<version>.zip produced by tools/dds_release.py.

.PARAMETER RdDirectory
    Working-documentation root.  It is written to config.dds.rd_directory.

.PARAMETER AdminPassword
    Initial admin password.  If omitted a strong random password is
    generated and printed once.

.PARAMETER Port
    HTTP port for config.dds.port (default 8000).

.PARAMETER PythonExe
    Python 3.12+ executable.  If omitted, py -3 or python is detected.

.PARAMETER SkipDependencies
    Do not run pip install (for an offline/pre-provisioned environment).

.PARAMETER ExpectedReleaseSha256
    Optional expected archive SHA-256.  Otherwise RELEASE-SHA256.txt
    next to the archive is used when present.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$InstallRoot,

    [Parameter(Mandatory = $true)]
    [string]$ReleaseZip,

    [Parameter(Mandatory = $true)]
    [string]$RdDirectory,
    [string]$AdminPassword = '',
    [int]$Port = 8000,
    [string]$PythonExe = '',
    [switch]$SkipDependencies,
    [string]$ExpectedReleaseSha256 = ''
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'


function Get-PasswordHash {
    param([string]$Password)
    $saltBytes = New-Object byte[] 16
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($saltBytes) } finally { $rng.Dispose() }
    $salt = (($saltBytes | ForEach-Object { $_.ToString('x2') }) -join '')
    $derive = [Security.Cryptography.Rfc2898DeriveBytes]::new(
        $Password, $saltBytes, 100000,
        [Security.Cryptography.HashAlgorithmName]::SHA256)
    try { $hashBytes = $derive.GetBytes(32) } finally { $derive.Dispose() }
    $hash = (($hashBytes | ForEach-Object { $_.ToString('x2') }) -join '')
    return [pscustomobject]@{ Hash = $hash; Salt = $salt }
}

function Fail {
    param([string]$Text)
    throw $Text
}

function Get-Sha256 {
    param([string]$Path)
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

if (-not (Test-Path -LiteralPath $ReleaseZip -PathType Leaf)) {
    Fail "Release archive not found: $ReleaseZip"
}
$ReleaseZip = (Resolve-Path -LiteralPath $ReleaseZip).Path
if (-not $ExpectedReleaseSha256) {
    $sidecar = Join-Path (Split-Path -Parent $ReleaseZip) 'RELEASE-SHA256.txt'
    if (Test-Path -LiteralPath $sidecar -PathType Leaf) {
        $ExpectedReleaseSha256 = ((Get-Content -LiteralPath $sidecar -TotalCount 1) -split '\s+')[0]
    }
}
if ($ExpectedReleaseSha256) {
    $actualSha = Get-Sha256 $ReleaseZip
    if ($actualSha -ne $ExpectedReleaseSha256.ToLowerInvariant()) {
        Fail "release SHA-256 mismatch: expected $ExpectedReleaseSha256, got $actualSha"
    }
}

$root = [IO.Path]::GetFullPath($InstallRoot)
if (Test-Path -LiteralPath $root) {
    if (@(Get-ChildItem -LiteralPath $root -Force).Count -gt 0) {
        Fail "clean install requires an empty target: $root"
    }
} else {
    New-Item -ItemType Directory -Force -Path $root | Out-Null
}

$stage = Join-Path ([IO.Path]::GetTempPath()) ('dds-install-' + [guid]::NewGuid().ToString('N'))
try {
    Expand-Archive -LiteralPath $ReleaseZip -DestinationPath $stage -Force
    $manifestPath = Join-Path $stage 'release_manifest.json'
    if (-not (Test-Path -LiteralPath $manifestPath -PathType Leaf)) {
        Fail 'release_manifest.json is missing from archive'
    }
    $manifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
    $version = [string]$manifest.version
    if (-not $version) { Fail 'release manifest has no version' }

    $sidecar = Join-Path $stage 'tools\dwg_extract\bin\dds-dwg-extract.exe'
    if (-not (Test-Path -LiteralPath $sidecar -PathType Leaf)) {
        Fail 'DWG sidecar is missing from archive'
    }
    if (-not (Test-Path -LiteralPath (Join-Path $stage 'dds_core') -PathType Container)) {
        Fail 'dds_core is missing from archive'
    }
    if (-not (Test-Path -LiteralPath (Join-Path $stage 'dds_web') -PathType Container)) {
        Fail 'dds_web is missing from archive'
    }
    if (-not (Test-Path -LiteralPath (Join-Path $stage 'run.py') -PathType Leaf)) {
        Fail 'run.py is missing from archive'
    }
    if (-not (Test-Path -LiteralPath (Join-Path $stage 'requirements.txt') -PathType Leaf)) {
        Fail 'requirements.txt is missing from archive'
    }

    foreach ($dir in @('dds_core', 'dds_web')) {
        Copy-Item -LiteralPath (Join-Path $stage $dir) -Destination (Join-Path $root $dir) -Recurse -Force
    }
    foreach ($file in @('run.py', 'requirements.txt')) {
        Copy-Item -LiteralPath (Join-Path $stage $file) -Destination (Join-Path $root $file) -Force
    }
    Copy-Item -LiteralPath $manifestPath -Destination (Join-Path $root 'release_manifest.json') -Force
    $configExample = Join-Path $stage 'config.json.example'
    if (Test-Path -LiteralPath $configExample -PathType Leaf) {
        Copy-Item -LiteralPath $configExample -Destination (Join-Path $root 'config.json.example') -Force
    }
    $defaultReferences = Join-Path $stage 'docs\default_references.json'
    if (Test-Path -LiteralPath $defaultReferences -PathType Leaf) {
        New-Item -ItemType Directory -Force -Path (Join-Path $root 'docs') | Out-Null
        Copy-Item -LiteralPath $defaultReferences -Destination (Join-Path $root 'docs\default_references.json') -Force
    }
    $deploySource = Join-Path $stage 'deploy'
    if (Test-Path -LiteralPath $deploySource -PathType Container) {
        Copy-Item -LiteralPath $deploySource -Destination (Join-Path $root 'deploy') -Recurse -Force
    }

    foreach ($dir in @('dds_assets', 'dds_tools', 'dds_base', 'dds_logs', 'dds_modules', 'docs')) {
        New-Item -ItemType Directory -Force -Path (Join-Path $root $dir) | Out-Null
    }
    $toolsBin = Join-Path $root 'dds_tools\dwg_extract\bin'
    New-Item -ItemType Directory -Force -Path $toolsBin, (Join-Path $root 'dds_assets\fonts\shx') | Out-Null
    $deployedSidecar = Join-Path $toolsBin 'dds-dwg-extract.exe'
    Copy-Item -LiteralPath $sidecar -Destination $deployedSidecar -Force
    $backupJob = Join-Path $stage 'tools\dds_backup_job.py'
    if (Test-Path -LiteralPath $backupJob -PathType Leaf) {
        Copy-Item -LiteralPath $backupJob -Destination (Join-Path $root 'dds_tools\dds_backup_job.py') -Force
    }
    # Strict runtime layout: tools is a release container, not a runtime dir.
    $legacyTools = Join-Path $root 'tools'
    if (Test-Path -LiteralPath $legacyTools) {
        Remove-Item -LiteralPath $legacyTools -Recurse -Force
    }
    if ((Get-Sha256 $deployedSidecar) -ne (Get-Sha256 $sidecar)) {
        Fail 'deployed sidecar hash mismatch'
    }

    $configPath = Join-Path $root 'config.json'
    if (-not (Test-Path -LiteralPath $configPath -PathType Leaf)) {
        if (-not (Test-Path -LiteralPath $configExample -PathType Leaf)) {
            Fail 'config.json.example is missing from archive'
        }
        Copy-Item -LiteralPath $configExample -Destination $configPath -Force
    }
    $config = Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json
    if ($null -eq $config.PSObject.Properties['dds'] -or $null -eq $config.dds) {
        $config | Add-Member -NotePropertyName dds -NotePropertyValue (New-Object PSObject) -Force
    }
    $config.dds.db_path = Join-Path $root 'dds_base\dds_database.db'
    $config.dds.modules_directory = Join-Path $root 'dds_modules'
    $config.dds.log_directory = Join-Path $root 'dds_logs'
    $config.dds.host = '0.0.0.0'
    $config.dds.port = $Port
    $config.dds.rd_directory = [IO.Path]::GetFullPath($RdDirectory)
    if ($null -eq $config.PSObject.Properties['dwg'] -or $null -eq $config.dwg) {
        $config | Add-Member -NotePropertyName dwg -NotePropertyValue (New-Object PSObject) -Force
    }
    $config.dwg.extractor_bin = $deployedSidecar
    $config.dwg.cache_directory = Join-Path $root 'dwg-cache'
    New-Item -ItemType Directory -Force -Path $config.dwg.cache_directory | Out-Null
    if ($null -eq $config.PSObject.Properties['runtime'] -or $null -eq $config.runtime) {
        $config | Add-Member -NotePropertyName runtime -NotePropertyValue (New-Object PSObject) -Force
    }
    $config.runtime.strict_layout = $true
    if (-not $AdminPassword) {
        $AdminPassword = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N').Substring(0, 8)
    }
    if ($null -ne $config.PSObject.Properties['auth'] -and $null -ne $config.auth.users -and @($config.auth.users).Count -gt 0) {
        $hashed = Get-PasswordHash $AdminPassword
        $user = $config.auth.users[0]
        $user | Add-Member -NotePropertyName password_hash -NotePropertyValue $hashed.Hash -Force
        $user | Add-Member -NotePropertyName salt -NotePropertyValue $hashed.Salt -Force
        if ($null -ne $user.PSObject.Properties['password']) { $user.PSObject.Properties.Remove('password') }
    } else {
        Fail 'config.json.example has no auth.users[0] entry'
    }
    [IO.File]::WriteAllText($configPath, ($config | ConvertTo-Json -Depth 50), (New-Object Text.UTF8Encoding($false)))

    $pythonArgs = @()
    if (-not $PythonExe) {
        $py = Get-Command py -ErrorAction SilentlyContinue
        if ($null -ne $py) {
            $PythonExe = $py.Source
            $pythonArgs = @('-3')
        } else {
            $python = Get-Command python -ErrorAction SilentlyContinue
            if ($null -eq $python) { Fail 'Python 3.12+ was not found; pass -PythonExe' }
            $PythonExe = $python.Source
        }
    }
    if ([IO.Path]::GetFileNameWithoutExtension($PythonExe) -eq 'py') {
        $pythonArgs = @('-3')
    }
    $venv = Join-Path $root '.venv'
    & $PythonExe @pythonArgs -m venv $venv
    if ($LASTEXITCODE -ne 0) { Fail 'python -m venv failed' }
    $venvPython = Join-Path $venv 'Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $venvPython -PathType Leaf)) { Fail "venv python not found: $venvPython" }
    & $venvPython -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)"
    if ($LASTEXITCODE -ne 0) { Fail 'Python 3.12+ is required' }
    if (-not $SkipDependencies) {
        & $venvPython -m pip install --upgrade pip
        if ($LASTEXITCODE -ne 0) { Fail 'pip upgrade failed' }
        & $venvPython -m pip install -r (Join-Path $root 'requirements.txt')
        if ($LASTEXITCODE -ne 0) { Fail 'dependency installation failed' }
    }
    & $venvPython (Join-Path $root 'run.py') '--validate-config' '--config' $configPath
    if ($LASTEXITCODE -ne 0) { Fail 'config validation failed' }

    Write-Host ''
    Write-Host ("DDS {0} installed to {1}" -f $version, $root) -ForegroundColor Green
    Write-Host ("Admin user: admin") -ForegroundColor Yellow
    Write-Host ("Admin password: see {0} (restricted file)" -f $configPath) -ForegroundColor Yellow
    Write-Host ("Start: {0} {1} --config {2}" -f $venvPython, (Join-Path $root 'run.py'), $configPath)
} finally {
    if (Test-Path -LiteralPath $stage) {
        Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue
    }
}
