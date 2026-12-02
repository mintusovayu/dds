$ErrorActionPreference='Stop'
$app='C:\DDS\app'
$share='D:\doc\DDS_CUTOVER'
$zip=Join-Path $share 'dds-1.1.91.zip'
$sha='57eb97d5151539e03a674275fe65f70d102d3379f90cccd43d6e7fe4ae9ed270'
$db=Join-Path $app 'dds_base\dds_database.db'
$dbpre=Join-Path $app 'dds_base\dds_database.db.pre-v30'
$old='C:\DDS\app.pre-1.1.91'
function Fail([string]$m){Write-Host "ERROR: $m" -ForegroundColor Red; exit 1}
Write-Host '== verify release ==' -ForegroundColor Cyan
if(-not (Test-Path $zip)){Fail "not found: $zip"}
$actual=(Get-FileHash $zip -Algorithm SHA256).Hash.ToLower()
if($actual -ne $sha){Fail "sha mismatch: $actual"}
Write-Host '== stop DDS ==' -ForegroundColor Cyan
$svc=Get-Service -Name 'DDS','DDSApp','DDS-Supervisor' -ErrorAction SilentlyContinue | Select-Object -First 1
$start=$null
if($svc){
  Stop-Service $svc.Name -Force
  $start={Start-Service $svc.Name}
  Write-Host "stopped service $($svc.Name)"
}else{
  $procs=@(Get-CimInstance Win32_Process | ? { $_.CommandLine -and $_.CommandLine -match 'C:\\DDS\\app\\run\.py' })
  if($procs.Count -gt 0){ $procs | % { Stop-Process -Id $_.ProcessId -Force } }
  $start={Start-Process -FilePath (Join-Path $app '.venv\Scripts\python.exe') -ArgumentList @((Join-Path $app 'run.py'),'--config',(Join-Path $app 'config.json')) -WorkingDirectory $app -WindowStyle Hidden}
  Write-Host 'stopped application process'
}
for($w=0;$w -lt 60;$w++){ if(-not (Test-NetConnection 127.0.0.1 -Port 8000 -InformationLevel Quiet -WarningAction SilentlyContinue)){break}; Start-Sleep -Seconds 1 }
Start-Sleep -Seconds 2
& (Join-Path $app '.venv\Scripts\python.exe') -c "import sqlite3; c=sqlite3.connect(r'$db'); c.execute('PRAGMA wal_checkpoint(TRUNCATE)'); c.close()"
Write-Host '== copy v29 DB (rollback) ==' -ForegroundColor Cyan
if(-not (Test-Path $db)){Fail "not found: $db"}
if(Test-Path $dbpre){Remove-Item $dbpre -Force}
Copy-Item $db $dbpre
if((Get-Item $dbpre).Length -ne (Get-Item $db).Length){Fail 'DB copy size mismatch'}
Write-Host '== deploy code ==' -ForegroundColor Cyan
New-Item -ItemType Directory -Path $old -Force | Out-Null
robocopy $app $old dds_web dds_core run.py requirements.txt /E | Out-Host
Expand-Archive $zip -DestinationPath $app -Force
Write-Host '== config ==' -ForegroundColor Cyan
$cfgPath=Join-Path $app 'config.json'
$cfg=Get-Content $cfgPath -Raw | ConvertFrom-Json
if(-not $cfg.security){$cfg | Add-Member -NotePropertyName security -NotePropertyValue ([pscustomobject]@{})}
$cfg.security | Add-Member -NotePropertyName login_max_attempts -NotePropertyValue 0 -Force
[IO.File]::WriteAllText($cfgPath, ($cfg|ConvertTo-Json -Depth 30), (New-Object System.Text.UTF8Encoding($false)))
Write-Host '== start + schema30 migration ==' -ForegroundColor Cyan
$env:DDS_SUPERVISOR_ALLOW_REMOTE='1'
& $start
$ok=$false
for($i=0;$i -lt 900;$i++){
  Start-Sleep -Seconds 2
  try{
    $r=Invoke-RestMethod 'http://127.0.0.1:8000/api/readyz' -TimeoutSec 5
    if($r.status -eq 'ready' -and $r.schema_version -eq 30){$ok=$true; $r|ConvertTo-Json -Depth 5; break}
    if($i % 15 -eq 0){Write-Host "waiting... schema=$($r.schema_version) status=$($r.status)"}
  }catch{}
}
if(-not $ok){Fail 'schema30 start did not become ready'}
Write-Host '== VACUUM v30 ==' -ForegroundColor Cyan
if($svc){Stop-Service $svc.Name -Force}else{Get-CimInstance Win32_Process | ? {$_.CommandLine -and $_.CommandLine -match 'C:\\DDS\\app\\run\.py'} | % {Stop-Process -Id $_.ProcessId -Force}}
Start-Sleep -Seconds 3
& (Join-Path $app '.venv\Scripts\python.exe') -c "import sqlite3; c=sqlite3.connect(r'$db'); c.execute('PRAGMA wal_checkpoint(TRUNCATE)'); c.execute('VACUUM'); c.close()"
Write-Host '== final start ==' -ForegroundColor Cyan
$env:DDS_SUPERVISOR_ALLOW_REMOTE='1'
& $start
for($i=0;$i -lt 900;$i++){Start-Sleep -Seconds 2; try{$r=Invoke-RestMethod 'http://127.0.0.1:8000/api/readyz' -TimeoutSec 5; if($r.status -eq 'ready' -and $r.schema_version -eq 30){$r|ConvertTo-Json -Depth 5; Write-Host 'DEPLOY OK' -ForegroundColor Green; exit 0}}catch{}}
Fail 'final start did not become ready'
