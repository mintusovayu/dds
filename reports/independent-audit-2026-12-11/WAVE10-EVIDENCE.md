# Wave 10 evidence — fail-safe login limiting

## Changes

- `login_max_attempts=0` no longer disables brute-force protection;
  it is raised to 5 unless `DDS_ALLOW_INSECURE_LOGIN=1` is explicit.
- Login limiter key is `username + client_ip`, so one user behind NAT
  does not block every other user.
- Docs updated.
- Test: `tests/test_security.py::test_zero_login_attempts_is_safe_by_default`.

## Verification

```text
pytest tests: 1858 passed, 4 skipped, 8 warnings
ruff: PASS
mypy: PASS
aspects: 25/25
behavior: 25/25
```
