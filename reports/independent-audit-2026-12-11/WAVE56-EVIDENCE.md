# Wave 5/6 evidence — transport/async and DWG color

## Changes

- Supervisor monitor stays alive after `max_restarts`; explicit retry
  resets the budget and starts a worker.
- Proxy timeout is selected by operation: long backup/restore/export/
  archive/diagnostic calls no longer use the 60-second default.
- `DdsApi` has a 30-second default timeout with `AbortSignal` support;
  long callers can override `timeoutMs`.
- RB_DocCard upload read/write is offloaded from the event loop.
- DWG `color_gray` is preserved through bbox filtering and layout
  projection; helper keeps handle alignment.
- Behavior contracts updated for proxy timeout, client timeout and
  color_gray alignment.
- Tests: `tests/test_dwg_scene.py`, `tests/js/check_dds_api.js`,
  `tests/test_supervisor.py`, `tests/test_architecture_rules.py`.

## Verification

```text
pytest tests: 1854 passed, 4 skipped, 8 warnings
ruff: PASS
mypy (396 files): PASS
aspects: 25/25
behavior: 25/25
quality gates: PASS
```

Evidence: `pytest-wave56.log`.

## Still open

- underlay pre-raster limits / byte budget;
- truncation notice;
- SHX cache enrichment;
- bounded sidecar output;
- bootstrap payload cache;
- layout/client cache hardening;
- timeout cancellation semantics for thread work.
