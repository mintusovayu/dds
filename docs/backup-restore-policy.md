# Backup / restore policy

## Startup is never gated by a backup

DDS must start without any backup file:

| State of configured DB | Startup behavior |
|---|---|
| file absent | normal start; schema is created in the configured DB |
| valid DB | normal start |
| corrupt/incompatible DB, valid backup exists | recovery DB is materialized from the newest valid backup |
| corrupt/incompatible DB, no valid backup | empty recovery DB; schema is created; startup continues |
| migration needs a safety backup but it cannot be created | migration is not applied; startup continues in recovery mode |

`DDS_RECOVERY_EMPTY=1` and the startup log explicitly report the
no-backup recovery path. A missing backup is **not** an error and must
not stop the process.

The migration safety gate remains: an existing schema is not migrated
without a verified backup. The process starts, but the old data is not
silently modified.

## Backup creation

Order of operations in `create_compressed_backup()`:

1. Validate source file and free space.
2. Take an exclusive per-directory lock (`.dds_backup.lock`, stale after
   6 hours).
3. Create a consistent SQLite snapshot through the SQLite backup API
   (`copy_database`).
4. `quick_check` the plain snapshot.
5. Stream-compress to `.xz` (fallback `.gz`), `fsync` the compressed file.
6. Materialize and `quick_check` the compressed file again
   (`verify_compressed=True`, default).
7. Write metadata atomically: temp file, `fsync`, `os.replace`, directory
   `fsync`.
8. Prune old `dds_backup_*` files only after the new metadata is durable.

Metadata is `dds_backup_<stamp>.db.xz.json` and contains source path,
schema version, document count, sizes, compression ratio, `quick_check`,
and SHA-256. SHA-256 is mandatory for new backups.

Concurrent backup of the same directory is rejected by the lock; a stale
lock is removed only after six hours.

## Restore

`restore_from_backup()`:

1. Optionally verifies metadata SHA-256.
2. Materializes the source into a temporary stage file.
3. Runs `quick_check`, schema compatibility and `PRAGMA foreign_key_check`
   on the stage.
4. Copies the existing original to a unique `*.corrupt.<stamp>.<uuid>.db`
   file and `fsync`s the copy. The original is not moved away first, so a
   crash cannot leave the target missing.
5. Atomically replaces the original with the validated stage.
6. Removes DB-bound sidecars (`-wal`, `-shm`, scan event/command stores),
   preserving the auth store.

A failed validation leaves the original untouched. Restore requires
`confirm=true` and a path from the validated candidate list.

## Retention and observability

- `backup_keep <= 0` disables pruning.
- Pruning never removes non-`dds_backup_*` files.
- `/api/system/metrics` reports `backup.latest`, `age_hours`, `count`,
  and `backup_missing` / `backup_stale` alerts.
- `tools/dds_backup_job.py` remains the scheduled/offline entry point.

## Supervisor access control

Supervisor admin surface is **fail-closed**:

| Endpoint | Access |
|---|---|
| `GET /healthz` | public liveness |
| `GET /api/bootstrap/status` | public reduced snapshot; full snapshot only with action token |
| `GET /api/bootstrap/telemetry` | action token |
| `GET /api/bootstrap/backups` | action token |
| `POST /api/bootstrap/backup` | action token |
| `POST /api/bootstrap/restore` | action token + `confirm=true` + candidate path |
| `POST /api/bootstrap/retry` | action token |
| `POST /api/bootstrap/migrate` | action token |
| all other paths | proxy to application auth |

The supervisor action token comes from
`DDS_SUPERVISOR_ACTION_TOKEN` or `DDS_SUPERVISOR_ACTION_TOKEN_FILE`.
If neither is configured, every admin action and action-bearing page is
denied; loopback is **not** an authorization signal. Token comparison is
constant-time. The token file should be readable only by the DDS service
account (`0600` on POSIX, restricted ACL on Windows).

The supervisor binds to loopback unless explicitly overridden with
`DDS_SUPERVISOR_ALLOW_REMOTE=1` behind a trusted proxy.

## Command state machine

Maintenance commands share one directory-wide lock
(`.dds_maintenance.lock`) and have explicit states:

```text
idle ──backup──► backup ──release──► idle
idle ──restore─► restore ──release─► idle
backup ──restore──► DENIED (409)
restore ──backup──► DENIED (409)
```

Rules:

- a backup holds the lock from snapshot through compression, verification,
  metadata write and prune;
- restore acquires the same lock before reading/materializing the backup;
- restore is rejected while a backup or another restore runs;
- backup is rejected while a restore runs;
- supervisor returns `409` with `command`/`age_seconds`; application API
  returns `409` with a stable detail;
- the full supervisor snapshot exposes the current `maintenance`
  state only with an action token;
- a crashed command leaves a stale lock, which is removed after six hours.

The lock is stored next to the database, not in the backup directory, so
an external backup directory cannot bypass mutual exclusion.

## Progress feedback

Long DB operations return operation state through
`GET /api/database/operations/{id}`:

```json
{"operation_id":"...","kind":"database-backup","status":"running",
 "stage":"compression","progress":42.0,"bytes_done":42,"bytes_total":100}
```

`POST /api/database/backup?background=true`,
`POST /api/database/restore?background=true` and
`GET /api/database/health?background=true` return `202` with
`operation_id`. The supervisor UI has its own live stage/action progress;
the main UI uses `DDSOperations` polling and shows progress in the status
bar and the operations panel.
