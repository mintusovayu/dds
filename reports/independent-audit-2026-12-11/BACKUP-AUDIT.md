# Backup / restore audit (2026-12-12)

## Scope

- `dds_core/infrastructure/database_backup.py`
- `dds_core/infrastructure/database_recovery.py`
- `run.py` startup/recovery policy
- `dds_web/bootstrap/supervisor*.py`
- `dds_web/routers/database.py`
- scheduled/offline wrappers (`tools/dds_backup_job.py`, release/target scripts)

## Findings and disposition

| # | Finding | Disposition |
|---|---|---|
| 1 | No inter-process backup lock; two backups could overwrite/prune concurrently | Fixed: `.dds_backup.lock`, stale after 6 h |
| 2 | Metadata JSON written non-atomically | Fixed: temp + fsync + `os.replace` + directory fsync |
| 3 | Compressed file was not rechecked by default | Fixed: `verify_compressed=True`; materialize + `quick_check` |
| 4 | Restore moved the original away before replacing it; crash window left no DB | Fixed: copy original aside, fsync, atomic replace |
| 5 | Preserved corrupt name could collide within one second | Fixed: UUID suffix |
| 6 | Snapshot/compressed files not explicitly fsynced | Fixed for snapshot, xz/gzip and metadata |
| 7 | App-created backup ignored `dds.backup_keep` | Fixed: route passes config keep through service/backend |
| 8 | Supervisor backup always used configured original DB, even in recovery | Fixed: uses active DB path from worker startup status |
| 9 | Supervisor telemetry was readable without the action token | Fixed: token required; internal client sends token |
| 10 | Token file could be world/group-readable | Fixed on POSIX: modes with group/other bits are denied |
| 11 | Startup docs implied backup was required | Fixed: explicit optional-backup policy and `DDS_RECOVERY_EMPTY` |
| 12 | Docs claimed zstd production backups, code writes xz | Fixed docs to xz (zstd remains restore-compatible) |
| 13 | Restore could start during backup; app/supervisor had no shared command state | Fixed: directory-wide `.dds_maintenance.lock`, explicit idle/backup/restore transitions, HTTP 409 |

## Startup policy

No backup is required to start. Valid DB → normal; missing DB → new
schema in configured DB; corrupt DB + valid backup → recovery from
backup; corrupt DB + no backup → empty recovery DB; migration without
backup is not applied (safety gate), but the process still starts.

## Remaining, deliberately not changed

- No off-host replication or encryption-at-rest for backups.
- Whole-DB backup only; no incremental/differential mode.
- Retention is count-based (`backup_keep`), not age/size-based.
- Restore is offline (worker stopped by supervisor; app API requires
  recovery mode).
- Backup readers are not locked against prune; writer lock only.
- Windows ACL for token file is documented but not programmatically
  verified.

## Verification

- `pytest tests/test_db_recovery.py tests/test_supervisor.py
  tests/test_supervisor_auth.py tests/test_supervisor_restore_e2e.py`
- Full `pytest tests -v`, coverage gate, ruff, mypy, lint-imports.
