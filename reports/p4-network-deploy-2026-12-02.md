# Phase P4: network, security, deployment gate

Дата: 2026-12-02  
Версия: **1.1.97**  
Tag: `v1.1.97-p4`  
Схема: **31**

## R-040. Trusted proxy / TLS

Кодовые изменения:

- HSTS теперь ставится, если запрос пришёл по HTTPS **или**
  `X-Forwarded-Proto: https` от настроенного trusted proxy;
- `SecurityHeadersMiddleware` использует `_scope_is_https()`;
- logout-cookie передаёт `security_settings` и не доверяет
  `X-Forwarded-Proto` от неизвестного клиента;
- supervisor по умолчанию остаётся loopback: remote host
  принудительно заменяется на `127.0.0.1` без
  `DDS_SUPERVISOR_ALLOW_REMOTE=1`;
- `DDS_TRUSTED_PROXY_CIDRS` по умолчанию только loopback.

Runbook: [docs/reverse-proxy.md](../docs/reverse-proxy.md) —
nginx/TLS, `X-Real-IP`, SSE buffering, Windows firewall, HSTS,
canary/rollback.

Фактическая установка nginx/IIS/TLS и firewall на target **не
выполнялась**: target отключён.

## R-041. Supervisor auth hardening

- action token по-прежнему fail-closed, включая loopback;
- добавлен `DDS_SUPERVISOR_ACTION_TOKEN_FILE`;
- файл читается на каждый запрос, поэтому токен можно ротировать
  атомарной заменой без рестарта;
- env-токен остаётся fallback.

## R-042. Deployment gate

Добавлен `tools/deploy_gate.py`:

- SHA-256 release;
- наличие `release_manifest.json`;
- `PRAGMA quick_check` (можно `--skip-quick-check` для большой
  read-only копии);
- schema version;
- наличие backup/checkpoint и свободного места.

Проверка gate на тестовой release/БД: `ok: true`.
Полный gate на target не запускался — target offline.

## Проверки

```text
unit .......................... 1229 passed
smoke ......................... 94 passed
ruff .......................... clean
mypy .......................... 258 files, no issues
docs links .................... OK
deployment gate fixture ....... ok
```

## Release

Собран из clean tag `v1.1.97-p4`:

```text
dist/dds-1.1.97.zip
files: 245
size:  1 003 692 bytes
SHA-256:
6146863cbad1db8980150b95bcb1a65ceea1eb36289b5d8d7a7197f79e726618
verify: OK
```

Git:

```text
73b6691 feat: harden trusted proxy headers and deployment gate
tag: v1.1.97-p4
git status: clean
```

## Target

```text
target:     1.1.92 / schema 30
state:      offline
P4 deploy:  not performed
```

Перед target rollout:

1. включить target;
2. сделать backup/checkpoint;
3. `tools/migrate_v31.py --apply`;
4. поднять 1.1.97 на loopback;
5. поставить reverse proxy/TLS и firewall;
6. проверить, что 8000 снаружи закрыт;
7. canary → full rollout.

## Готовность к P5

P4 code/runbook/gate готовы. Можно переходить к P5:
CI perf/bench schema31, coverage gates, clean release, legacy
cleanup.
