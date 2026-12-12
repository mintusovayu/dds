# DDS-REM-002 evidence

## P0.1 DWG sidecar

- Rebuilt `tools/dwg_extract/bin/dds-dwg-extract.exe` from
  `SCENE_EXTRACTOR_VERSION=68` source.
- PE32+ x86-64 console; SHA
  `6c739394deca1a71859f2981663252f0794a56be87dfc4cd2b54aa6033a4930d`.
- `ExpectedSidecarSha256` updated.
- New test `tests/test_sidecar_hash_consistency.py`.
- Release archive contains the same sidecar SHA.

## P0.2 Aspect ownership

- `owner_map()` now uses the same `matched_files()`/`Path.glob`
  semantics as aspect slices.
- Missing influences added; `check_aspects --check` remains green with
  real ownership.
- New test `tests/test_aspect_ownership_semantics.py` checks domain,
  scan and web ownership.
- Dead globs replaced (`test_highlight*`, smoke UI, domain tests);
  duplicate `documents.py` entrypoint removed.

## P0.3 Windows lock

- `_pid_alive` uses `OpenProcess` + `GetExitCodeProcess` on Windows;
  no `os.kill(pid,0)`.
- Tests `tests/test_maintenance_lock_windows.py`.

## P0.4 Restore/backup

- Restore removes old sidecars before `os.replace`, so a crash cannot
  pair new DB with old WAL/SHM.
- Backup writes `.part.xz`, verifies, then atomically renames; metadata
  path points to final artifact.
- Failed compression removes `.part`/final artifacts.
- Existing restore/backup tests pass.

## P0.5 Relation transaction

- Reverted chunk commits to a single `execute_write_many` transaction.
- Test `tests/test_document_relation_batch.py` asserts one transaction.

## P1 security

- Supervisor strips both `X-DDS-Client-IP` and
  `X-DDS-Client-IP-Secret`.
- Worker rejects internal IP header when
  `DDS_SUPERVISOR_CHILD=1` and secret unset.
- Tests `tests/test_security.py`, `tests/test_supervisor.py`.

## Consistency

- Feedback contract uses actual `done` state; no fictitious cancel.
- Startup future/too-old condition aligned to `reject`.
- `.importlinter` regenerated from `architecture/exceptions.yaml`.
- `.pre-commit` paths fixed to `architecture/*`.
- docs deployment archive contents corrected.
- startup telemetry ignored.

## Verification

```text
pytest tests: 1866 passed, 4 skipped, 8 warnings
coverage: 80.35% line / 68.70% branch (gates 80/68)
ruff: PASS
mypy (396 files): PASS
lint-imports: 5/5
aspects: 25/25
behavior: 25/25
docs consistency: PASS
markdown links: PASS
```

## Release

```text
1.4.36
sha256: 4c1855b3f19152c37fbee817cda86fbe84cfe5c880aefbbb2dcab3f83b88a854
sidecar: 6c739394deca1a71859f2981663252f0794a56be87dfc4cd2b54aa6033a4930d
target bundle: dist/dds-1.4.36-target-deploy.zip (unzip -t OK)
```

Target host deploy/smoke not executed: host unavailable from this
session. Local archive/hash/sidecar checks pass.
