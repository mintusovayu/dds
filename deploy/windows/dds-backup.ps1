# Task Scheduler: ежедневный backup DDS.
$ErrorActionPreference = "Stop"
Set-Location C:\DDS
& C:\DDS\.venv\Scripts\python.exe C:\DDS\tools\dds_backup_job.py --config C:\DDS\config.json
if ($LASTEXITCODE -ne 0) { throw "DDS backup failed: $LASTEXITCODE" }
