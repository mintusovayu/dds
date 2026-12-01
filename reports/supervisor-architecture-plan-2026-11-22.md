# План: супервизор запуска DDS

Дата: 2026-11-22

## 1. Цель

Убрать любые блокирующие операции из внешнего HTTP-процесса.
Внешний порт открывается сразу, а тяжёлые операции БД/миграции/
инициализации выполняет дочерний процесс.

## 2. Схема

```text
┌─────────────────────────────────────────────────────────────┐
│ Supervisor :8000                                            │
│  - /healthz                                                 │
│  - /api/bootstrap/status                                    │
│  - / (maintenance page)                                     │
│  - reverse proxy после READY                                │
└──────────────────────────┬──────────────────────────────────┘
                           │ spawn / monitor
┌──────────────────────────▼──────────────────────────────────┐
│ Application worker :8001 (localhost)                        │
│  - preflight БД                                             │
│  - миграции                                                 │
│  - FastAPI lifespan                                         │
│  - полноценное приложение                                   │
└─────────────────────────────────────────────────────────────┘
```

## 3. Состояния

```text
STARTING
  → WORKER_STARTING
  → DATABASE_CHECK
  → MIGRATION
  → APP_INITIALIZING
  → READY
  → FAILED / STOPPED
```

Supervisor всегда отвечает на `/healthz` и `/api/bootstrap/status`.
Обычные запросы до READY получают `503` и `Retry-After`.

## 4. Supervisor

Файлы:

- `dds_web/bootstrap/supervisor.py` — новый;
- `run.py` — режимы `--supervisor` (по умолчанию) и `--worker`;
- `dds_web/bootstrap/startup_status.py` — общий формат статуса.

Обязанности:

1. Сразу занять внешний порт.
2. Запустить child `python run.py --worker --internal-port N`.
3. Читать статус child из `DDS_STARTUP_STATUS_FILE`.
4. Показывать maintenance HTML/JSON.
5. Когда child готов — проксировать HTTP на внутренний порт.
6. При смерти child — показывать ошибку и последние строки лога.
7. Не блокироваться на `quick_check`, миграции или БД.

## 5. Application worker

- выполняет безопасный preflight;
- миграцию только в auto/ask/never согласно режиму;
- запускает uvicorn на `127.0.0.1` внутреннего порта;
- пишет статус в JSON-файл;
- при падении supervisor видит код возврата и лог.

## 6. Статус-протокол

Файл обновляется атомарно:

```json
{
  "phase": "database_check",
  "message": "Проверка схемы БД",
  "pid": 1234,
  "started_at": 1795310000.0,
  "updated_at": 1795310003.2,
  "ready": false,
  "error": ""
}
```

Supervisor добавляет:

```json
{
  "supervisor_pid": 1200,
  "worker_pid": 1234,
  "worker_alive": true,
  "elapsed_seconds": 3.2,
  "ready": false
}
```

## 7. HTTP

```text
GET  /healthz                200 ready / 503 not ready
GET  /api/bootstrap/status   статус
GET  /                       maintenance page / proxy
POST /api/bootstrap/retry    перезапуск worker (админ/loopback)
```

До READY:

- `/` — maintenance;
- любые API — 503 JSON с `Retry-After`;
- статика — 503 (кроме inline CSS maintenance).

После READY — прозрачный HTTP-proxy.

## 8. Proxy

- stdlib `http.client`/`ThreadingHTTPServer`;
- методы GET/POST/PUT/PATCH/DELETE/HEAD;
- проброс cookie/заголовков;
- streaming для SSE;
- удаление hop-by-hop заголовков;
- таймауты;
- без WebSocket в первом инкременте.

## 9. Тесты

### Unit

- статус-файл обновляется атомарно;
- supervisor status JSON;
- maintenance HTML;
- proxy GET/POST;
- 503 до ready;
- retry/kill worker;
- child exit code → FAILED.

### Integration

- supervisor поднимает порт до готовности child;
- `/healthz` 503 → 200;
- после ready запросы проксируются;
- child с искусственной задержкой не блокирует `/healthz`;
- Ctrl+C завершает child и supervisor.

### Smoke

- `run.py --direct` сохраняет старый путь для быстрых smoke;
- отдельный smoke-supervisor на свободном порту.

## 10. Rollout

1. Добавить `--direct` для совместимости.
2. Default `run.py` → supervisor.
3. Smoke-тесты продолжают работать через `--direct`.
4. Новый supervisor-smoke.
5. На целевой машине — backup, затем запуск supervisor.
