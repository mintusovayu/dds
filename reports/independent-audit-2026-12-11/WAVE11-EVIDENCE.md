# Wave 11 evidence — UI pending and install output

## Changes

- Login form disables submit and exposes `aria-busy` while the request is pending.
- Windows install/target scripts no longer print the admin password;
  they point to the restricted `config.json`.
- Behavior contracts updated for no-console-secret and login pending state.
- Tests: `tests/test_windows_scripts.py`, `tests/smoke/test_p2_ux.py`.

## Verification

```text
pytest tests: 1858 passed, 4 skipped, 8 warnings
ruff: PASS
mypy: PASS
aspects: 25/25
behavior: 25/25
```
