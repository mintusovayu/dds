# Wave 8 evidence — index minimality

## Changes

- Removed redundant `idx_documents_file_hash`: `UNIQUE(file_hash)` already
  provides the B-tree.
- Schema v38 drops the old index on upgrade.
- Stale scan query uses the `(status, heartbeat_at)` index.
- DWG bootstrap reuses the payload cache.
- Tests: `tests/test_database_redundant_index.py`,
  `tests/test_query_plans.py`, `tests/test_dwg_router.py`.

## Verification

```text
pytest tests: 1856 passed, 4 skipped, 8 warnings
ruff: PASS
mypy: PASS
aspects: 25/25
behavior: 25/25
```
