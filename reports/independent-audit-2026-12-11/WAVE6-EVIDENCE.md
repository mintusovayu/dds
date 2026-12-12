# Wave 6 evidence — DWG and backup hardening

## Changes

- Underlay pixel budget is checked before `get_pixmap`, not after.
- Sidecar JSON payload is capped at 512 MiB before parsing.
- Failed compression removes the final `.xz` artifact.
- Restore materialization is inside the cleanup `try`, so failed
  materialization leaves no staging database.
- DWG viewer hint reports partial/truncated scenes.
- Tests:
  - `tests/test_dwg_asset_renderer_limits.py`
  - `tests/test_dwg_subprocess_contract.py`
  - `tests/test_db_recovery.py`
  - `tests/test_dwg_scene.py`

## Verification

```text
pytest tests: 1855 passed, 4 skipped, 8 warnings
ruff: PASS
mypy (396 files): PASS
aspects: 25/25
behavior: 25/25
```

Evidence: `pytest-wave6-final.log`.

## Still open

- SHX cache enrichment is now applied on disk-cache hits; cache key still open;
- bootstrap payload cache;
- layout/client cache hardening;
- async timeout cancellation;
- relation batch isolation;
- P2 indexes/pools/a11y;
- target deploy/smoke.
