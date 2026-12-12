# Wave 9 evidence — supervisor client-IP authentication

## Changes

- Supervisor generates a per-process `DDS_SUPERVISOR_CLIENT_IP_SECRET`
  and passes it to the worker.
- Proxied requests carry `X-DDS-Client-IP-Secret`.
- `client_ip()` accepts `X-DDS-Client-IP` from loopback only when the
  shared secret matches; otherwise it falls back to the direct peer.
- Backward-compatible when the secret is unset (direct app/test use).
- Tests: `tests/test_security.py`, `tests/test_supervisor.py`,
  `tests/test_auto_login_security.py`.

## Verification

```text
pytest tests: 1857 passed, 4 skipped, 8 warnings
ruff: PASS
mypy: PASS
aspects: 25/25
behavior: 25/25
```

## Still open

- brute-force config (`login_max_attempts=0`);
- install-script plaintext passwords;
- async timeout cancellation;
- relation batch isolation;
- P2 pool/N+1/WAL/a11y.
