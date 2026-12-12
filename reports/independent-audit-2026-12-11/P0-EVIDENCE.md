# P0 evidence — DDS-REM-001.1

## BKP-01 — restore preserves WAL/SHM

- `dds_core/infrastructure/database_recovery.py` copies `-wal`/`-shm`
  next to the corrupt preserved DB, fsyncs them, and returns
  `preserved_sidecars`.
- `dds_core/infrastructure/maintenance_lock.py`:
  - lock payload has owner `token` + `pid`;
  - release removes only own token and own pid;
  - live stale lock is not reclaimed;
  - dead stale lock is reclaimed;
  - lock race returns `MaintenanceBusyError`, never raw `FileExistsError`.
- Tests:
  - `tests/test_restore_preserves_wal.py`
  - `tests/test_maintenance_lock_identity.py`
  - `tests/test_db_recovery.py`

## SEC-01 — admin cannot auto-login by IP

- `dds_web/auto_login.py` asks `AuthService.get_user_role()`.
- `dds_web/auth_service.py` exposes a typed `get_user_role()`.
- Admin role is denied in IP auto-login; password/step-up is required.
- Ordinary user auto-login still works.
- Docs/config example updated.
- Tests:
  - `tests/test_admin_auto_login_step_up.py`
  - `tests/test_auto_login_security.py`

## Behavior contracts

Updated:

- `architecture/behavior/backup_restore.yaml`:
  `restore-sidecar-preservation`
- `architecture/behavior/concurrency_locks.yaml`:
  `lock-owner-identity`
- `architecture/behavior/auth_access.yaml`:
  `no-admin-auto-login`
- `architecture/behavior/security_surface.yaml`:
  `no-admin-auto-login`

## Verification

```text
pytest tests: 1849 passed, 4 skipped, 8 warnings
ruff: PASS
mypy (396 files): PASS
aspects: 25 aspects, every scoped file claimed
behavior: 25 contracts
quality gates: PASS
markdown links: PASS
```

Evidence log: `pytest-p0-final2.log`.

## Release 1.4.19

```text
dist/dds-1.4.19.zip
sha256: bfa71bf25add401cf432cec55ca47ce7dcc1d10bdb6984d0109e590ec6d83718

dist/dds-1.4.19-target-deploy.zip
unzip -t: OK
```

Target deploy/smoke not executed: target is not reachable from this
session. This remains the only open P0 delivery item.
