$ErrorActionPreference = 'Stop'

$app     = 'C:\DDS\app'
$share   = 'D:\doc\DDS_CUTOVER'
$zip     = Join-Path $share 'dds-1.1.90.zip'
$old     = 'C:\DDS\app.pre-1.1.90'
$sha     = '1e9300ed440532fece2d2b200b92a0c2ac118044007747a5f5aa71dcaa11be56'
$db      = Join-Path $app 'dds_base\dds_database.db'

function Fail([string]$message) { Write-Host "ERROR: $message" -ForegroundColor Red; exit 1 }

Write-Host '== 1. Verify target paths ==' -ForegroundColor Cyan
if (-not (Test-Path $app)) { Fail "not found: $app" }
if (-not (Test-Path $zip)) { Fail "not found: $zip" }
if (-not (Test-Path $db))  { Fail "not found: $db" }

Write-Host '== 2. Verify release hash ==' -ForegroundColor Cyan
$actual = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower()
if ($actual -ne $sha) { Fail "release SHA-256 mismatch: $actual" }

Write-Host '== 3. Wait for completed backup ==' -ForegroundColor Cyan
$backupDir = Join-Path $app 'dds_base\backups'
$meta = Get-ChildItem $backupDir -Filter 'dds_backup_*.db.xz.json' -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $meta) { Fail 'backup metadata (.db.xz.json) not found; wait until backup completes' }
$m = Get-Content $meta.FullName -Raw | ConvertFrom-Json
if ($m.quick_check -ne 'ok') { Fail "backup quick_check is not ok: $($m.quick_check)" }
Write-Host ("backup: {0} schema={1} docs={2}" -f $meta.Name, $m.schema_version, $m.documents)

Write-Host '== 4. Stop DDS ==' -ForegroundColor Cyan
$svc = Get-Service -Name 'DDS','DDSApp','DDS-Supervisor' -ErrorAction SilentlyContinue | Select-Object -First 1
$start = $null
if ($svc) {
    Stop-Service $svc.Name -Force
    $start = { Start-Service $svc.Name }
    Write-Host "stopped service: $($svc.Name)"
} else {
    $procs = @(Get-CimInstance Win32_Process |
        Where-Object { $_.CommandLine -and $_.CommandLine -match 'C:\\DDS\\app\\run\.py' })
    $start = {
        Start-Process -FilePath (Join-Path $app '.venv\Scripts\python.exe') `
            -ArgumentList @((Join-Path $app 'run.py'), '--config', (Join-Path $app 'config.json')) `
            -WorkingDirectory $app -WindowStyle Hidden
    }
    if ($procs.Count -gt 0) {
        $procs | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
        Write-Host ("stopped processes: " + (($procs | ForEach-Object { $_.ProcessId }) -join ', '))
    } else {
        Write-Host 'DDS already stopped; continuing with deployment.'
    }
}

Write-Host '== 5. Save old code ==' -ForegroundColor Cyan
New-Item -ItemType Directory -Path $old -Force | Out-Null
robocopy $app $old dds_web dds_core run.py requirements.txt /E | Out-Host

Write-Host '== 6. Deploy archive ==' -ForegroundColor Cyan
Expand-Archive $zip -DestinationPath $app -Force

Write-Host '== 7. Patch config ==' -ForegroundColor Cyan
$cfgPath = Join-Path $app 'config.json'
$cfg = Get-Content $cfgPath -Raw | ConvertFrom-Json
if (-not $cfg.security) {
    $cfg | Add-Member -NotePropertyName security -NotePropertyValue ([pscustomobject]@{})
}
$cfg.security | Add-Member -NotePropertyName login_max_attempts -NotePropertyValue 0 -Force
$json = $cfg | ConvertTo-Json -Depth 30
[IO.File]::WriteAllText($cfgPath, $json, (New-Object System.Text.UTF8Encoding($false)))

Write-Host '== 8. Remove retired themes ==' -ForegroundColor Cyan
Remove-Item (Join-Path $app 'static\css\theme-forest.css'),
            (Join-Path $app 'static\css\theme-purple.css'),
            (Join-Path $app 'static\css\theme-sunset.css') -ErrorAction SilentlyContinue

Write-Host '== 9. Start DDS ==' -ForegroundColor Cyan
& $start
$ok = $false
for ($i = 0; $i -lt 60; $i++) {
    Start-Sleep -Seconds 2
    try {
        $r = Invoke-RestMethod 'http://127.0.0.1:8000/api/readyz' -TimeoutSec 5
        if ($r.status -eq 'ready') { $ok = $true; $r | ConvertTo-Json -Depth 5; break }
    } catch { }
}
if (-not $ok) { Fail 'DDS did not become ready within 120 seconds' }
Write-Host 'DEPLOY OK' -ForegroundColor Green
