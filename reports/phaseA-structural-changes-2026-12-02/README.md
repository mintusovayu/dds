# Phase A: структурные изменения

Дата: 2026-12-02
Версия: 1.1.84
Основание: [Phase A execution](../phaseA-execution-2026-12-01.md)

Цель диаграмм — показать **положительные структурные изменения**
после Phase A: где переместилась граница доверия, какие поверхности
закрыты, какие инварианты появились и чем они защищены.

## 1. Canonical client IP: до/после

[Открыть диаграмму](diagrams/auth-before-after.png)

### До

```text
client
  → nginx $proxy_add_x_forwarded_for
  → supervisor passes headers as-is
  → app client_ip() берёт первый XFF
  → rate-limit / auto-login по подделанному IP
```

Проблема: клиентский `X-Forwarded-For` попадал в доверенную
цепочку первым элементом.

### После

```text
client
  → nginx: X-Real-IP=$remote_addr, X-Forwarded-For=""
  → supervisor: trusted proxy CIDR, strip IP headers,
                canonical X-DDS-Client-IP
  → app: internal header → X-Real-IP → peer
  → rate-limit / auto-login / audit по одному canonical IP
```

Положительный эффект:

- XFF больше не является источником IP;
- auto-login нельзя активировать spoof-заголовком;
- rate-limit нельзя обойти сменой XFF;
- аудит и сессии видят один IP.

## 2. Supervisor surface

[Открыть диаграмму](diagrams/supervisor-surface.png)

### Было

- `/api/bootstrap/status` публично отдавал `log_tail`, crash history,
  пути;
- supervisor мог слушать внешний интерфейс;
- maintenance page показывала полный snapshot без токена.

### Стало

```text
PUBLIC:
  /healthz
  /api/bootstrap/status → ready/phase/worker_alive/elapsed

TOKEN:
  full status (log_tail, paths, crash history)
  /api/bootstrap/backups
  restore / backup / migrate / retry

DEFAULT BIND: 127.0.0.1
  (DDS_SUPERVISOR_ALLOW_REMOTE=1 — explicit opt-in)
```

Положительный эффект:

- минимизирована публичная поверхность;
- чувствительные данные не утекают без action token;
- loopback по умолчанию;
- admin-мутации fail closed.

## 3. API trust matrix

[Открыть диаграмму](diagrams/api-trust-matrix.png)

```text
/api/healthz, /api/readyz     PUBLIC
/api/* (остальное)            SESSION
scan start/cancel             ADMIN
settings/logs/imports         ADMIN
database/backup/restore       ADMIN
diagnostics/metrics/alerts    ADMIN
```

Положительный эффект:

- единая router-level проверка auth;
- рекурсивный route inventory не позволяет добавить route без auth;
- отдельный admin inventory;
- SSE также защищён.

## 4. Auth store

[Открыть диаграмму](diagrams/auth-store.png)

Положительные изменения:

- persistent SQLite auth store;
- сессии переживают restart web-worker;
- TTL cleanup удаляет expired;
- auto-login использует canonical IP;
- нет `:memory:` auth store в production.

## 5. Общая карта контроля

[Открыть диаграмму](diagrams/security-controls-overview.png)

Новая структурная граница:

```text
client → nginx (X-Real-IP, XFF cleared)
       → supervisor (loopback, token, canonical header)
       → app (canonical IP, API auth, admin gates)
       → auth store (persistent, TTL)
```

Правила защищены тестами:

- `tests/test_security.py`;
- `tests/test_supervisor.py`;
- `tests/test_supervisor_auth.py`;
- `tests/test_api_auth.py`;
- `tests/test_auth_store_persistence.py`.

## 6. Проверки Phase A

```text
unit/API .......................... 1164 passed
smoke/Playwright .................. 95 passed
ruff .............................. clean
mypy .............................. 249 files, strict
lint-imports ...................... 5/5 kept
```

## 7. Ограничение

Диаграммы отражают **код и архитектуру 1.1.84**. Target
`192.168.0.151` недоступен, поэтому production-развёртывание
Phase A и проверка на реальном ingress ещё не выполнены.
