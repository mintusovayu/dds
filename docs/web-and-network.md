# Web, сеть и обратная связь

## Стек

FastAPI + Jinja2 + vanilla JS/IIFE + SSE. `dds_web/api.py` агрегирует
routers; `dds_web/context.py` — зависимости; `bootstrap/components.py`
собирает runtime.

## HTTP

- `/api/*` требует сессию, кроме `/api/healthz`, `/api/readyz`;
- admin-мутации — `AdminSessionDep`;
- supervisor проксирует worker только на loopback;
- `X-Real-IP` принимается только от trusted proxy;
- `X-DDS-Client-IP` — только от supervisor с shared secret;
- ошибки API: `ApiError`/JSON `{detail/code}`; без утечки путей и секретов.

## Клиентский транспорт

`DdsApi` — единая точка:

- same-origin credentials;
- JSON/text;
- `ApiError(status,payload)`;
- `AbortSignal`;
- default timeout 30s (`timeoutMs` override для долгих операций).

SSE (`sse.js`): EventSource, Last-Event-ID, backoff до 5 попыток,
terminal events. `scan.error`/`scan.completed` завершают поток; пустой
payload не success.

## Таймауты

`OperationTimeouts` в config; proxy supervisor выбирает бюджет по
операции:

- 60s default;
- 620s index refresh/backup/restore/export/archive;
- 3000s database health.

Долгие операции должны быть `202 + operation_id`, а не висеть в HTTP.

## Обратная связь

- operation registry: stage/progress/percent/error/cancel;
- statusbar/panel/supervisor maintenance;
- loading/empty/error/success/partial для каждого view;
- SSE heartbeat для idle scan;
- никаких «вечных running» без terminal события.

## Статика и UI

`?v={{ build_hash }}` cache-busting; bundles собираются
`tools/build_frontend_bundle.py`. Темы — CSS tokens. Stateful icon
controls — glyph + aria state. Frontend bundles должны быть
закоммичены (тест `release_bundle`).

## Supervisor

Внешний процесс:

- `/healthz`, `/api/bootstrap/status` (public snapshot);
- maintenance page;
- admin actions по action token;
- restart/retry, proxy, timeout;
- monitor не завершается после max_restarts; retry сбрасывает бюджет.

## Проверки

`tests/test_supervisor*.py`, `tests/test_scan_sse.py`,
`tests/test_telemetry_sse_load.py`, `tests/js/check_dds_api.js`,
smoke `tests/smoke/**`.
