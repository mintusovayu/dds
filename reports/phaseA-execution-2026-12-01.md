# Phase A: Security containment — выполнено

Дата: 2026-12-01
Версия: 1.1.84
Схема: 29

## 1. A-01 Canonical client IP

Реализовано:

- `dds_web/security.py::client_ip` больше не читает
  `X-Forwarded-For`;
- приоритет источников:
  1. `X-DDS-Client-IP` от локального supervisor;
  2. `X-Real-IP` от доверенного reverse proxy;
  3. TCP peer.
- supervisor:
  - `DDS_TRUSTED_PROXY_CIDRS` (default loopback);
  - принимает `X-Real-IP` только от trusted proxy;
  - удаляет `X-Real-IP`, `X-Forwarded-For`, `X-DDS-Client-IP`;
  - проставляет canonical `X-DDS-Client-IP` для HTTP и WebSocket.
- nginx:
  ```nginx
  proxy_set_header X-Real-IP $remote_addr;
  proxy_set_header X-Forwarded-For "";
  ```

Тесты:

- `tests/test_security.py`:
  - trusted X-Real-IP;
  - untrusted header ignored;
  - внутренний header только loopback;
  - XFF spoof игнорируется.
- `tests/test_supervisor_auth.py`:
  - canonical IP supervisor;
  - forwarded chain не влияет.

## 2. A-02 Supervisor surface

- `SupervisorState.public_snapshot()` — только
  `ready/phase/worker_alive/elapsed_seconds`;
- `/api/bootstrap/status` без токена — public snapshot;
- с action token — полный snapshot с `log_tail`;
- maintenance page без токена получает только public snapshot;
- `/healthz` больше не отдаёт error/пути;
- supervisor по умолчанию слушает loopback; не-loopback host
  принудительно заменяется, если не задан
  `DDS_SUPERVISOR_ALLOW_REMOTE=1`;
- admin-мутации остаются fail-closed.

Тесты:

- `tests/test_supervisor.py::test_public_status_does_not_expose_logs_or_paths`;
- existing supervisor auth tests.

## 3. A-03 API auth

- рекурсивный route-inventory тест;
- 401 для всех `/api`, кроме health/ready;
- отдельный inventory test для admin-зависимостей:
  settings, logs, imports, database, diagnostics, metrics,
  scan/start/cancel;
- SSE auth.

## 4. A-04 Auth store / auto-login

- auth store уже persistent SQLite;
- добавлены тесты:
  - сессия и пользователь переживают создание нового AuthService;
  - cleanup удаляет истёкшие сессии из store;
- auto-login использует `client_ip` (canonical);
- обновлена документация.

## 5. A-05 Security suite

Покрыто:

- XFF spoof matrix;
- internal header spoof;
- trusted/untrusted proxy;
- supervisor status/log leakage;
- admin route inventory;
- auth store persistence;
- security headers (существующий тест).

## 6. Проверки

```text
unit/API .......................... 1164 passed
smoke/Playwright .................. 95 passed
ruff .............................. clean
mypy .............................. 249 files, strict
lint-imports ...................... 5/5 kept
bundle check ...................... актуален
```

## 7. Release

```text
dist/dds-1.1.84.zip
SHA-256: 9a85caab59570b8a75dfe8e89a8c618f440d584bb88b2ac2bc6e6e10af84fc27
files: 242
verify: OK
```

## 8. Target actions

Target `192.168.0.151` недоступен. После включения:

1. Backup DB/WAL/SHM/auth store.
2. Выставить:
   - `DDS_SUPERVISOR_ACTION_TOKEN`;
   - `DDS_TRUSTED_PROXY_CIDRS`;
   - nginx `X-Real-IP`/пустой XFF.
3. Deploy `1.1.84`.
4. Проверить:
   - `/api/search` без cookie → 401;
   - XFF spoof не меняет IP/auto-login/rate-limit;
   - `/api/bootstrap/status` без token не содержит log_tail;
   - с token — содержит;
   - supervisor bind loopback/nginx;
   - login/rate-limit/auto-login.
5. Rollback к backup и предыдущему релизу.

## 9. Готовность Phase B

Локальная Phase A завершена.
**К Phase B можно переходить.**
Target-развёртывание остаётся отдельной операцией после
восстановления доступности target.
