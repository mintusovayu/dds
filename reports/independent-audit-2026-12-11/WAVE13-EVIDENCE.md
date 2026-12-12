# Wave 13 evidence — installer password hash

## Changes

- `create_auth_service()` accepts `password_hash` + `salt` from
  config.json (PBKDF2-HMAC-SHA256).
- Windows install and target scripts generate the hash with .NET
  `Rfc2898DeriveBytes` and write hash/salt instead of `password`.
- Docs updated.
- Tests: `tests/test_auth_config_hash.py`, `tests/test_windows_scripts.py`.

## Verification

```text
pytest tests: 1859 passed, 4 skipped, 8 warnings
ruff: PASS
mypy: PASS
aspects: 25/25
behavior: 25/25
```
