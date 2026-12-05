# Phase G: target rollout (schema v30)

Release: `1.1.91`  
Target: `192.168.0.151`  
App: `C:\DDS\app`  
DB: `C:\DDS\app\dds_base\dds_database.db`

## Artifact

```text
\\192.168.0.151\Share\DDS_CUTOVER\dds-1.1.91.zip
SHA-256 57eb97d5151539e03a674275fe65f70d102d3379f90cccd43d6e7fe4ae9ed270
files 244
```

## Runbook

On target as administrator:

```powershell
powershell -ExecutionPolicy Bypass -File C:\DDS\app\deploy-1.1.91.ps1
```

The script:

1. verifies the archive hash;
2. stops DDS and waits for port 8000 to close;
3. checkpoints WAL;
4. creates a plain v29 rollback copy
   `dds_base\dds_database.db.pre-v30`;
5. saves old code to `C:\DDS\app.pre-1.1.91`;
6. deploys the minimal 1.1.91 archive;
7. starts DDS and waits for schema30;
8. stops DDS, runs offline `VACUUM`;
9. starts DDS and verifies `ready` + schema30.

Expected:

```text
app: 1.1.91
schema_version: 30
documents: 154311
status: ready
```

## Rollback

```powershell
Stop-Service DDS -Force
Copy-Item C:\DDS\app\dds_base\dds_database.db.pre-v30 `
  C:\DDS\app\dds_base\dds_database.db -Force
Remove-Item C:\DDS\app\dds_base\dds_database.db-wal,
  C:\DDS\app\dds_base\dds_database.db-shm -ErrorAction SilentlyContinue
robocopy C:\DDS\app.pre-1.1.91 C:\DDS\app dds_web dds_core run.py requirements.txt /E
Start-Service DDS
```

Do not start the rollout until the pre-v30 copy exists and is the same
size as the source DB.

## Verification

- external `/api/readyz` 200, schema30;
- login, search, document card;
- themes exactly five;
- no page_text.normalized_text;
- `quick_check=ok`;
- DB size after VACUUM lower than 19 GB.

## Current target state (pre-rollout check)

```text
http://192.168.0.151:8000/api/readyz
status: ready
schema_version: 29
documents: 154311
```

The v30 rollout has not been executed yet. The archive and deploy
script are present on target; the target still runs 1.1.90/schema29.

## Executed 2026-12-02

The administrator ran:

```powershell
powershell -ExecutionPolicy Bypass -File C:\DDS\app\deploy-1.1.91.ps1
```

Verified from the deployment host:

```text
HTTP /api/readyz          200
status                    ready
schema_version            30
documents                 154311
page_text                 2294601
DB size                   14,488,043,520 bytes
pre-v30 backup            19,265,601,536 bytes
quick_check               ok
integrity_check           ok
foreign_key_violations    0
freelist_count            0
```

Disk reclaimed by migration + VACUUM:

```text
19,265,601,536 - 14,488,043,520 = 4,777,558,016 bytes (~4.45 GiB)
```

Target files:

```text
C:\DDS\app\dds_core\domain\config.py  APP_VERSION = 1.1.91
C:\DDS\app\dds_base\dds_database.db.pre-v30  exists
```

UI verification:

- login and logo;
- search `гидро` → 11 rows;
- file-type chips and object codes;
- themes exactly coffee/dark/green/nord/ocean;
- no vertical overflow at 1440×900;
- real user auto-login events are logged with app_version=1.1.91,
  db_schema_version=30.

Rollback remains available through `dds_database.db.pre-v30` and
`C:\DDS\app.pre-1.1.91`.

## Post-D-01 code update

Release `1.1.92` contains the keyset cursor implementation. No DB
schema change relative to 1.1.91; rollout is a short code-only update:

```powershell
powershell -ExecutionPolicy Bypass -File C:\DDS\app\deploy-1.1.92.ps1
```

Target remains on schema 30.
