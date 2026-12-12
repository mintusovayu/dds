# Wave 14 evidence — WAL checkpoint on close

## Changes

- `SQLiteAdapter.close()` runs `PRAGMA wal_checkpoint(TRUNCATE)` before
  closing the writer, bounding WAL growth when the adapter shuts down.
- Test: `tests/test_wal_checkpoint_on_close.py`.
- Behavior invariant: `wal-checkpoint-on-close`.

## Verification

```text
pytest tests: 1860 passed, 4 skipped, 8 warnings
ruff: PASS
mypy: PASS
aspects: 25/25
behavior: 25/25
```
