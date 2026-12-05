# DDS 1.1.90 — target deployment runbook

Target: `192.168.0.151`  
App: `C:\DDS\app`  
DB: `C:\DDS\app\dds_base\dds_database.db`  
Release: `\\192.168.0.151\Share\DDS_CUTOVER\dds-1.1.90.zip`  
SHA-256: `1e9300ed440532fece2d2b200b92a0c2ac118044007747a5f5aa71dcaa11be56`  
Files: 429

## Current target state (verified read-only)

- HTTP: `ready`
- app: 1.1.76
- schema: 28
- documents: 154311
- DB: 19,141,136,384 bytes
- backup started: `dds_backup_20261202_012956.db.xz` (in progress)

## Access boundary

- SMB `Share` (`D:\doc`) is writable as `fulledit`.
- SMB `C$`, `D$`, `ADMIN$` are denied.
- SMB share cannot write `C:\DDS\app`.
- RDP credentials are valid, but the user is **not allowed** to access
  the server (Remote Desktop policy).
- WinRM credentials are rejected.

Therefore the release is published, but the service replacement/restart
must be performed by an administrator with access to `C:\DDS\app`.

## Before starting

1. Wait until the running backup has finished:
   `C:\DDS\app\dds_base\backups\dds_backup_20261202_012956.db.xz.json`
   must exist with `quick_check = ok` and `schema_version = 28`.
2. Verify release hash:
   `Get-FileHash D:\doc\DDS_CUTOVER\dds-1.1.90.zip -Algorithm SHA256`
   Expected: `1e9300ed440532fece2d2b200b92a0c2ac118044007747a5f5aa71dcaa11be56`.
3. Verify old app code exists: `C:\DDS\app`, `.venv`, `config.json`,
   `dds_base`.

## Cutover

```powershell
# 1. Stop service (choose the actual target mechanism)
Stop-Service DDS -Force
# or: Stop-ScheduledTask -TaskName DDS

# 2. Guard: port must be closed
Test-NetConnection 127.0.0.1 -Port 8000

# 3. DB safety copy after stop
Copy-Item C:\DDS\app\dds_base\dds_database.db `
  C:\DDS\app\dds_base\dds_database.db.pre-1.1.90 -Force
Remove-Item C:\DDS\app\dds_base\dds_database.db-wal,
  C:\DDS\app\dds_base\dds_database.db-shm -ErrorAction SilentlyContinue

# 4. Save previous code (config/db not copied)
$old='C:\DDS\app.pre-1.1.90'
New-Item -ItemType Directory -Path $old -Force | Out-Null
robocopy C:\DDS\app $old dds_web dds_core dds_base\__none__ `
  run.py requirements.txt /E

# 5. Deploy archive over app (config and dds_base preserved)
Expand-Archive D:\doc\DDS_CUTOVER\dds-1.1.90.zip `
  -DestinationPath C:\DDS\app -Force

# 6. Disable login lockout in the preserved config
$cfgPath='C:\DDS\app\config.json'
$cfg=Get-Content $cfgPath -Raw | ConvertFrom-Json
if (-not $cfg.security) {
  $cfg | Add-Member -NotePropertyName security -NotePropertyValue ([pscustomobject]@{})
}
$cfg.security | Add-Member -NotePropertyName login_max_attempts -NotePropertyValue 0 -Force
$cfg | ConvertTo-Json -Depth 30 | Set-Content $cfgPath -Encoding UTF8

# 7. Remove retired themes left by the old release
Remove-Item C:\DDS\app\static\css\theme-forest.css,
  C:\DDS\app\static\css\theme-purple.css,
  C:\DDS\app\static\css\theme-sunset.css -ErrorAction SilentlyContinue

# 8. Start service
Start-Service DDS
# or: Start-ScheduledTask -TaskName DDS
```

## Verify

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/readyz | ConvertTo-Json -Depth 5
```

Expected:

```text
status: ready
schema_version: 29
documents: 154311
```

Then verify:

- login as local admin;
- search `гидро`;
- document card and PDF actions;
- tag mode `FIT` → type **Расходомер**;
- themes: Dark / Coffee / Green / Nord / Ocean, Nord dark;
- page fits without vertical scrollbar;
- file badge and date alignment;
- backup/restore endpoints.

## Rollback

```powershell
Stop-Service DDS -Force
Copy-Item C:\DDS\app\dds_base\dds_database.db.pre-1.1.90 `
  C:\DDS\app\dds_base\dds_database.db -Force
Remove-Item C:\DDS\app\dds_base\dds_database.db-wal,
  C:\DDS\app\dds_base\dds_database.db-shm -ErrorAction SilentlyContinue
robocopy C:\DDS\app.pre-1.1.90 C:\DDS\app dds_web dds_core run.py requirements.txt /E
Start-Service DDS
```

Do not deploy until the target backup is complete.
