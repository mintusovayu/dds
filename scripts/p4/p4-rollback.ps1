#Requires -RunAsAdministrator
<#
P4 rollback: remove Caddy/firewall, restore pre-P4 config and HTTP/8000.
Run on target as administrator.
#>
param(
    [string]$AppDir = 'C:\DDS\app',
    [string]$ProxyDir = 'C:\DDS\proxy',
    [string]$DdsServiceName = 'DDS'
)
$ErrorActionPreference = 'Stop'
$configPath = Join-Path $AppDir 'config.json'
$serviceName = 'DDSProxy'

function Fail([string]$message) { Write-Host "ERROR: $message" -ForegroundColor Red; exit 1 }
$backup = Get-ChildItem $AppDir -Filter 'config.json.pre-p4-*' -ErrorAction SilentlyContinue |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $backup) { Fail 'config.json.pre-p4-* not found' }

Write-Host '== stop/remove Caddy ==' -ForegroundColor Cyan
$caddy = Get-Service -Name $serviceName -ErrorAction SilentlyContinue
if ($caddy) {
    Stop-Service $caddy.Name -Force -ErrorAction SilentlyContinue
    & sc.exe delete $serviceName | Out-Null
    Start-Sleep -Seconds 2
}

Write-Host '== remove P4 firewall rules ==' -ForegroundColor Cyan
foreach ($name in @('DDS HTTPS 443', 'DDS HTTP 80 redirect', 'DDS block direct 8000')) {
    Get-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
}

Write-Host '== restore config ==' -ForegroundColor Cyan
Copy-Item $backup.FullName $configPath -Force
[Environment]::SetEnvironmentVariable('DDS_SUPERVISOR_ALLOW_REMOTE', '1', 'Machine')
[Environment]::SetEnvironmentVariable('DDS_SUPERVISOR_ACTION_TOKEN_FILE', $null, 'Machine')

$service = Get-Service -Name $DdsServiceName -ErrorAction SilentlyContinue
if (-not $service) { Fail "DDS service not found: $DdsServiceName" }
if ($service.Status -ne 'Running') { Start-Service $service.Name; Start-Sleep -Seconds 3 }

for ($i = 0; $i -lt 90; $i++) {
    try {
        $ready = Invoke-RestMethod 'http://127.0.0.1:8000/api/readyz' -TimeoutSec 3
        if ($ready.status -eq 'ready') {
            Write-Host "ROLLBACK OK: HTTP 8000 ready, schema=$($ready.schema_version), documents=$($ready.documents)" -ForegroundColor Green
            Write-Host "Restored: $($backup.FullName)"
            exit 0
        }
    } catch { }
    Start-Sleep -Seconds 1
}
Fail 'rollback started DDS but ready did not return'
