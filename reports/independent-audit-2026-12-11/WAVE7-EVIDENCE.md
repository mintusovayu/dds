# Wave 7 evidence — bootstrap cache and lease query

## Changes

- DWG `/bootstrap` uses the same payload cache as `/scene` and `/tiles`.
- Stale scan heartbeat query uses the `(status, heartbeat_at)` index
  instead of `COALESCE(...)`, so stale recovery can range-scan.
- Tests: `tests/test_dwg_router.py`, `tests/test_scan_state_v29.py`.

## Verification

```text
pytest tests: 1855 passed, 4 skipped, 8 warnings
ruff: PASS
mypy: PASS
aspects: 25/25
behavior: 25/25
```
