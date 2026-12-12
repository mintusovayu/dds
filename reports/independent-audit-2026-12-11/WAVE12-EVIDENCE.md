# Wave 12 evidence — accessibility polish

## Changes

- Skip link targets `#main-content` on every page, not the search-only input.
- Main content has `id="main-content"`.
- Connection live region updates its DOM only when quality changes,
  reducing repeated screen-reader announcements.
- Tests: `tests/smoke/test_p2_ux.py`, `tests/test_frontend_static.py`.

## Verification

```text
pytest tests: 1858 passed, 4 skipped, 8 warnings
ruff: PASS
mypy: PASS
aspects: 25/25
behavior: 25/25
```
