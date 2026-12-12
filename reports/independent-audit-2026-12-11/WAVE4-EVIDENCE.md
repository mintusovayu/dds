# Wave 4 evidence — security/UX

## Changes

- `DocumentUtils.escapeHtml()` now escapes `& < > " '` and is safe for
  quoted HTML attributes; fixes stored-XSS path through file/layer names.
- Dynamic application responses carry `Cache-Control: no-store` and
  `Vary: Cookie`; static assets excluded.
- Supervisor JSON/maintenance responses receive nosniff, XFO, referrer
  policy and CSP headers.
- Non-admin users see a recovery notice instead of actionable restore
  controls; restore API remains admin-only.
- Tests:
  - `tests/js/check_document_utils.js`
  - `tests/test_security.py`
  - `tests/test_supervisor.py`
  - `tests/test_auto_login_security.py`

## Verification

```text
pytest tests: 1853 passed, 4 skipped, 8 warnings
ruff: PASS
mypy (396 files): PASS
aspects: 25/25
behavior: 25/25
quality gates: PASS
```

Evidence: `pytest-wave4-final.log`.

## Still open from Wave 4

- `login_max_attempts=0` remains an explicit local-dev setting.
- `X-DDS-Client-IP` still trusts loopback; shared-secret hardening is open.
- install-script plaintext password remains open.
