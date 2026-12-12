#Requires -RunAsAdministrator
<#
P4: TLS reverse proxy (Caddy), loopback supervisor, firewall.
Run on target as administrator.

  powershell -ExecutionPolicy Bypass -File C:\DDS\app\p4\p4-caddy-setup.ps1 `
    -DdsHost dds.local -TrustedCidr 192.168.0.0/24
#>
param(
    [string]$AppDir = 'C:\DDS\app',
    [string]$ProxyDir = 'C:\DDS\proxy',
    [string]$CaddyExe = 'C:\DDS\proxy\caddy.exe',
    [string]$DdsHost = 'dds.local',
    [string]$TrustedCidr = '192.168.0.0/24',
    [string]$DdsServiceName = 'DDS'
)

$ErrorActionPreference = 'Stop'
$configPath = Join-Path $AppDir 'config.json'
$tokenDir = Join-Path $AppDir 'secrets'
$tokenPath = Join-Path $tokenDir 'supervisor-token.txt'
$caddyFile = Join-Path $ProxyDir 'Caddyfile'
$caddyData = Join-Path $ProxyDir 'data'
$rootCert = Join-Path $ProxyDir 'root.crt'
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$configBackup = Join-Path $AppDir "config.json.pre-p4-$stamp"
$serviceName = 'DDSProxy'

function Fail([string]$message) { Write-Host "ERROR: $message" -ForegroundColor Red; throw $message }
function Get-DdsService {
    $service = Get-Service -Name $DdsServiceName -ErrorAction SilentlyContinue
    if (-not $service) { Fail "DDS service not found: $DdsServiceName" }
    return $service
}
function Start-Dds($service) {
    if ($service.Status -ne 'Running') { Start-Service $service.Name }
    for ($i = 0; $i -lt 90; $i++) {
        try {
            $ready = Invoke-RestMethod 'http://127.0.0.1:8000/api/readyz' -TimeoutSec 3
            if ($ready.status -eq 'ready') { return }
        } catch { }
        Start-Sleep -Seconds 1
    }
    Fail 'DDS did not become ready on loopback 8000'
}
function Stop-Dds($service) {
    if ($service.Status -eq 'Running') { Stop-Service $service.Name -Force }
    for ($i = 0; $i -lt 60; $i++) {
        if (-not (Get-NetTCPConnection -State Listen -LocalPort 8000 -ErrorAction SilentlyContinue)) { return }
        Start-Sleep -Seconds 1
    }
    Fail 'DDS port 8000 did not close'
}

if (-not (Test-Path $configPath)) { Fail "config not found: $configPath" }
if (-not (Test-Path $CaddyExe -PathType Leaf)) { Fail "caddy.exe not found: $CaddyExe" }
New-Item -ItemType Directory -Path $ProxyDir -Force | Out-Null
$caddyInProxy = Join-Path $ProxyDir 'caddy.exe'
if ($CaddyExe -ne $caddyInProxy) { Copy-Item $CaddyExe $caddyInProxy -Force }
$CaddyExe = $caddyInProxy
if (-not (Get-Command curl.exe -ErrorAction SilentlyContinue)) { Fail 'curl.exe not found' }

# Backup gate: require a completed quick_check backup.
$backupDir = Join-Path $AppDir 'dds_base\backups'
$backupMeta = Get-ChildItem $backupDir -Filter 'dds_backup_*.db.xz.json' -ErrorAction SilentlyContinue |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $backupMeta) { Fail 'no completed dds backup (missing .xz.json)' }
$meta = Get-Content $backupMeta.FullName -Raw | ConvertFrom-Json
if ($meta.quick_check -ne 'ok') { Fail "backup quick_check is not ok: $($meta.quick_check)" }
if ($null -eq $meta.PSObject.Properties['schema_version']) {
    Fail 'backup metadata has no schema_version'
}
# Public readyz intentionally exposes only status; document/schema checks
# belong to the authenticated database health endpoint.
try {
    $ready = Invoke-RestMethod 'http://127.0.0.1:8000/api/readyz' -TimeoutSec 5
    if ($ready.status -ne 'ready') { Fail "DDS is not ready: $($ready.status)" }
} catch {
    Fail "DDS readiness failed: $_"
}

New-Item -ItemType Directory -Path $ProxyDir -Force | Out-Null
New-Item -ItemType Directory -Path $caddyData -Force | Out-Null
New-Item -ItemType Directory -Path $tokenDir -Force | Out-Null
Copy-Item $configPath $configBackup -Force
$service = Get-DdsService
Write-Host "== stop DDS ==" -ForegroundColor Cyan
Stop-Dds $service

$restoreOnFailure = $false
try {
    Write-Host '== update DDS config ==' -ForegroundColor Cyan
    $cfg = Get-Content $configPath -Raw | ConvertFrom-Json
    $cfg.dds.host = '127.0.0.1'
    $cfg.dds.port = 8000
    if (-not $cfg.security) {
        $cfg | Add-Member -NotePropertyName security -NotePropertyValue ([pscustomobject]@{})
    }
    $cfg.security | Add-Member -NotePropertyName headers_enabled -NotePropertyValue $true -Force
    $cfg.security | Add-Member -NotePropertyName hsts_seconds -NotePropertyValue 31536000 -Force
    $cfg.security | Add-Member -NotePropertyName trusted_proxies -NotePropertyValue @('127.0.0.1/32', '::1/128') -Force
    $json = $cfg | ConvertTo-Json -Depth 100
    [IO.File]::WriteAllText($configPath, $json, (New-Object System.Text.UTF8Encoding($false)))

    Write-Host '== action token ==' -ForegroundColor Cyan
    if (-not (Test-Path $tokenPath)) {
        $bytes = New-Object byte[] 32
        $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
        try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
        [IO.File]::WriteAllText($tokenPath, [Convert]::ToBase64String($bytes), (New-Object System.Text.UTF8Encoding($false)))
    }
    & icacls.exe $tokenPath /inheritance:r /grant:r '*S-1-5-18:(R)' '*S-1-5-32-544:(F)' | Out-Null
    [Environment]::SetEnvironmentVariable('DDS_SUPERVISOR_ACTION_TOKEN_FILE', $tokenPath, 'Machine')
    [Environment]::SetEnvironmentVariable('DDS_SUPERVISOR_ALLOW_REMOTE', '0', 'Machine')

    Write-Host '== Caddyfile ==' -ForegroundColor Cyan
    $caddyConfig = @"
{
    admin off
    local_certs
}
https://$DdsHost {
    tls internal
    encode zstd gzip
    request_body {
        max_size 100MB
    }
    reverse_proxy 127.0.0.1:8000 {
        flush_interval -1
        header_up Host {http.request.host}
        header_up X-Forwarded-Host {http.request.host}
        header_up X-Real-IP {remote_host}
        header_up X-Forwarded-Proto https
    }
}
http://$DdsHost {
    redir https://{host}{uri}
}
"@
    [IO.File]::WriteAllText($caddyFile, $caddyConfig, (New-Object System.Text.UTF8Encoding($false)))
    & $CaddyExe validate --config $caddyFile
    if ($LASTEXITCODE -ne 0) { Fail 'Caddyfile validation failed' }

    Write-Host '== start DDS on loopback ==' -ForegroundColor Cyan
    Start-Dds $service

    Write-Host '== Caddy service ==' -ForegroundColor Cyan
    $old = Get-Service -Name $serviceName -ErrorAction SilentlyContinue
    if ($old) {
        Stop-Service $old.Name -Force -ErrorAction SilentlyContinue
        & sc.exe delete $serviceName | Out-Null
        Start-Sleep -Seconds 2
    }
    New-Service -Name $serviceName `
        -BinaryPathName "`"$CaddyExe`" run --config `"$caddyFile`"" `
        -DisplayName 'DDS TLS Proxy' -StartupType Automatic | Out-Null
    & sc.exe failure $serviceName reset= 86400 actions= restart/5000/restart/10000/restart/30000 | Out-Null
    Start-Service $serviceName
    Start-Sleep -Seconds 3

    Write-Host '== firewall ==' -ForegroundColor Cyan
    foreach ($name in @('DDS HTTPS 443', 'DDS HTTP 80 redirect', 'DDS block direct 8000')) {
        Get-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    }
    New-NetFirewallRule -DisplayName 'DDS HTTPS 443' -Direction Inbound -Action Allow `
        -Protocol TCP -LocalPort 443 -Profile Domain,Private -RemoteAddress $TrustedCidr | Out-Null
    New-NetFirewallRule -DisplayName 'DDS HTTP 80 redirect' -Direction Inbound -Action Allow `
        -Protocol TCP -LocalPort 80 -Profile Domain,Private -RemoteAddress $TrustedCidr | Out-Null
    New-NetFirewallRule -DisplayName 'DDS block direct 8000' -Direction Inbound -Action Block `
        -Protocol TCP -LocalPort 8000 | Out-Null

    Write-Host '== root CA ==' -ForegroundColor Cyan
    $candidates = @(
        'C:\ProgramData\Caddy\pki\authorities\local\root.crt',
        (Join-Path $env:APPDATA 'Caddy\pki\authorities\local\root.crt'),
        'C:\Windows\System32\config\systemprofile\AppData\Roaming\Caddy\pki\authorities\local\root.crt',
        'C:\Windows\System32\config\systemprofile\AppData\Local\Caddy\pki\authorities\local\root.crt'
    )
    $found = $null
    for ($i = 0; $i -lt 30 -and -not $found; $i++) {
        $found = $candidates | Where-Object { Test-Path $_ -PathType Leaf } | Select-Object -First 1
        if (-not $found) { Start-Sleep -Seconds 1 }
    }
    if ($found) {
        Copy-Item $found $rootCert -Force
        & certutil.exe -addstore -f Root $rootCert | Out-Null
        Write-Host "root CA: $rootCert"
    } else {
        Write-Host 'WARNING: root CA not found; pass it to clients manually' -ForegroundColor Yellow
    }

    Write-Host '== verify ==' -ForegroundColor Cyan
    $code = & curl.exe -k -s -o NUL -w '%{http_code}' --resolve "${DdsHost}:443:127.0.0.1" "https://$DdsHost/api/readyz"
    if ($code -ne '200') { Fail "TLS readiness failed: HTTP $code" }
    Write-Host "TLS ready: https://$DdsHost/api/readyz -> 200" -ForegroundColor Green
    Write-Host "DDS config backup: $configBackup"
    Write-Host "Root CA: $rootCert"
    Write-Host 'P4 SETUP OK' -ForegroundColor Green
} catch {
    Write-Host "P4 setup failed: $_" -ForegroundColor Red
    Stop-Service $serviceName -Force -ErrorAction SilentlyContinue
    $failedProxy = Get-Service -Name $serviceName -ErrorAction SilentlyContinue
    if ($failedProxy) { & sc.exe delete $serviceName | Out-Null }
    foreach ($name in @('DDS HTTPS 443', 'DDS HTTP 80 redirect', 'DDS block direct 8000')) {
        Get-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    }
    Copy-Item $configBackup $configPath -Force
    [Environment]::SetEnvironmentVariable('DDS_SUPERVISOR_ALLOW_REMOTE', '1', 'Machine')
    try { Start-Service $service.Name -ErrorAction SilentlyContinue } catch { }
    throw
}
