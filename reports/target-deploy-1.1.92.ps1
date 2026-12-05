$ErrorActionPreference='Stop'
$app='C:\DDS\app'
$share='D:\doc\DDS_CUTOVER'
$zip=Join-Path $share 'dds-1.1.92.zip'
$sha='dfbdc6d818148b80dae62697cce2d9bfa53dbd9d0f0e31d7bd2e79b247675d0e'
$old='C:\DDS\app.pre-1.1.92'
function Fail([string]$m){Write-Host "ERROR: $m" -ForegroundColor Red; exit 1}
if(-not (Test-Path $zip)){Fail "not found: $zip"}
$actual=(Get-FileHash $zip -Algorithm SHA256).Hash.ToLower()
if($actual -ne $sha){Fail "sha mismatch: $actual"}
$svc=Get-Service -Name 'DDS','DDSApp','DDS-Supervisor' -ErrorAction SilentlyContinue | Select-Object -First 1
$start=$null
if($svc){Stop-Service $svc.Name -Force; $start={Start-Service $svc.Name}}
else{
  $procs=@(Get-CimInstance Win32_Process | ? { $_.CommandLine -and $_.CommandLine -match 'C:\\DDS\\app\\run\.py' })
  $procs | % { Stop-Process -Id $_.ProcessId -Force }
  $start={Start-Process -FilePath (Join-Path $app '.venv\Scripts\python.exe') -ArgumentList @((Join-Path $app 'run.py'),'--config',(Join-Path $app 'config.json')) -WorkingDirectory $app -WindowStyle Hidden}
}
for($w=0;$w -lt 60;$w++){ if(-not (Test-NetConnection 127.0.0.1 -Port 8000 -InformationLevel Quiet -WarningAction SilentlyContinue)){break}; Start-Sleep -Seconds 1 }
New-Item -ItemType Directory -Path $old -Force | Out-Null
robocopy $app $old dds_web dds_core run.py requirements.txt /E | Out-Host
Expand-Archive $zip -DestinationPath $app -Force
$cfgPath=Join-Path $app 'config.json'
$cfg=Get-Content $cfgPath -Raw | ConvertFrom-Json
if(-not $cfg.security){$cfg | Add-Member -NotePropertyName security -NotePropertyValue ([pscustomobject]@{})}
$cfg.security | Add-Member -NotePropertyName login_max_attempts -NotePropertyValue 0 -Force
[IO.File]::WriteAllText($cfgPath, ($cfg|ConvertTo-Json -Depth 30), (New-Object System.Text.UTF8Encoding($false)))
$env:DDS_SUPERVISOR_ALLOW_REMOTE='1'
& $start
for($i=0;$i -lt 120;$i++){Start-Sleep -Seconds 2; try{$r=Invoke-RestMethod 'http://127.0.0.1:8000/api/readyz' -TimeoutSec 5; if($r.status -eq 'ready' -and $r.schema_version -eq 30){$r|ConvertTo-Json -Depth 5; Write-Host 'DEPLOY OK 1.1.92' -ForegroundColor Green; exit 0}}catch{}}
Fail '1.1.92 did not become ready'
