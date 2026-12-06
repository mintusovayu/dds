#Requires -RunAsAdministrator
<#
P4 preflight. Read-only checks for target DDS.
Usage:
  powershell -ExecutionPolicy Bypass -File p4-preflight.ps1
#>
param(
    [string]$AppDir = 'C:\DDS\app',
    [string]$CaddyExe = 'C:\DDS\proxy\caddy.exe',
    [string]$DdsServiceName = 'DDS'
)

$ErrorActionPreference = 'Stop'
function Check([string]$name, [bool]$ok, [string]$detail = '') {
    [pscustomobject]@{ check = $name; ok = $ok; detail = $detail }
}
$results = @()
$results += Check 'administrator' $true
$svc = Get-Service -Name $DdsServiceName -ErrorAction SilentlyContinue
$results += Check 'dds-service' ($null -ne $svc) $(if ($svc) { $svc.Status.ToString() } else { 'not found' })
try {
    $ready = Invoke-RestMethod 'http://127.0.0.1:8000/api/readyz' -TimeoutSec 5
    $results += Check 'dds-ready' ($ready.status -eq 'ready') ("schema=$($ready.schema_version) documents=$($ready.documents)")
} catch {
    $results += Check 'dds-ready' $false $_.Exception.Message
}
$results += Check 'caddy-exe' (Test-Path $CaddyExe -PathType Leaf) $CaddyExe
foreach ($port in 443, 80) {
    $listener = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue
    $results += Check "port-$port-free" ($null -eq $listener) $(if ($listener) { ($listener.LocalAddress -join ',') } else { 'free' })
}
$listener8000 = Get-NetTCPConnection -State Listen -LocalPort 8000 -ErrorAction SilentlyContinue
$results += Check 'port-8000-listening' ($null -ne $listener8000) $(if ($listener8000) { ($listener8000.LocalAddress -join ',') } else { 'not listening' })
$configPath = Join-Path $AppDir 'config.json'
$config = $null
if (Test-Path $configPath) {
    try { $config = Get-Content $configPath -Raw | ConvertFrom-Json; $results += Check 'config-json' $true $configPath }
    catch { $results += Check 'config-json' $false $_.Exception.Message }
} else {
    $results += Check 'config-json' $false $configPath
}
if ($config) {
    $results += Check 'supervisor-host' ($config.dds.host -eq '127.0.0.1') "host=$($config.dds.host)"
    $trusted = @($config.security.trusted_proxies)
    $results += Check 'trusted-proxies' ($trusted -contains '127.0.0.1/32') ($trusted -join ',')
}
$backupDir = Join-Path $AppDir 'dds_base\backups'
$backup = Get-ChildItem $backupDir -Filter 'dds_backup_*.db.xz.json' -ErrorAction SilentlyContinue |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
$results += Check 'fresh-backup' ($null -ne $backup) $(if ($backup) { $backup.Name } else { 'none' })
if ($backup) {
    try {
        $meta = Get-Content $backup.FullName -Raw | ConvertFrom-Json
        $results += Check 'backup-quick-check' ($meta.quick_check -eq 'ok') "quick_check=$($meta.quick_check) schema=$($meta.schema_version) documents=$($meta.documents)"
        try {
            $current = Invoke-RestMethod 'http://127.0.0.1:8000/api/readyz' -TimeoutSec 5
            $results += Check 'backup-documents-current' ([int]$meta.documents -eq [int]$current.documents) "backup=$($meta.documents) current=$($current.documents)"
        } catch { $results += Check 'backup-documents-current' $false $_.Exception.Message }
    } catch { $results += Check 'backup-quick-check' $false $_.Exception.Message }
}
$free = (Get-PSDrive -Name ((Get-Item $AppDir).PSDrive.Name)).Free
$results += Check 'free-space' ($free -gt 1GB) ("{0:N1} GB" -f ($free / 1GB))
$results | Format-Table -AutoSize
if (@($results | Where-Object { -not $_.ok }).Count -gt 0) {
    Write-Host 'PREFLIGHT: NOT READY' -ForegroundColor Yellow
    exit 1
}
Write-Host 'PREFLIGHT: OK' -ForegroundColor Green
