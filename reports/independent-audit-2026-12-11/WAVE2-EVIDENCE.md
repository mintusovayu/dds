# Wave 2 evidence — scan truth

## Changes

- Heartbeat failures are logged and retried instead of killing the
  heartbeat task (`scan_orchestrator.py`).
- `complete_scan` is terminal-idempotent after stale recovery and uses
  `WHERE status = 'running'` for the transition write.
- Scan state contract aligned with `ScanStatus` (`interrupted`, no
  fictional `stopping/cancelled/failed`).
- `remove_missing_documents` checks `cancel_requested` before deleting.
- SSE without event bus emits explicit `scan.error` instead of `{}`.
- Primary scan task failure publishes a terminal `ScanCompleted(error)`.
- Tests:
  - `tests/test_scan_transitions.py`
  - `tests/test_scan_sse.py`
  - `tests/test_scan_finalization_cancel.py`

## Verification

```text
pytest tests: 1852 passed, 4 skipped, 8 warnings
ruff: PASS
mypy (396 files): PASS
aspects: 25/25
behavior: 25/25
quality gates: PASS
```

Evidence: `pytest-wave2.log`.

## Release 1.4.20

```text
dist/dds-1.4.20.zip
sha256: 832005a6a4f71cb130b84481b9dccd184baa31e66d941fe47f0962fc97c5b173
```
