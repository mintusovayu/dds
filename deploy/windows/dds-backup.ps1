# Task Scheduler: ежедневный backup DDS.
$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$python = Join-Path $root ".venv\Scripts\python.exe"
$config = Join-Path $root "config.json"
$job = Join-Path $root "dds_tools\dds_backup_job.py"
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { throw "DDS python not found: $python" }
if (-not (Test-Path -LiteralPath $config -PathType Leaf)) { throw "DDS config not found: $config" }
if (-not (Test-Path -LiteralPath $job -PathType Leaf)) { throw "DDS backup job not found: $job" }
& $python $job --config $config
if ($LASTEXITCODE -ne 0) { throw "DDS backup failed: $LASTEXITCODE" }
