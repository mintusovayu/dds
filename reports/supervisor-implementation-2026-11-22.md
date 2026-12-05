# Супервизор запуска: реализация и проверка

Дата: 2026-11-22
Связанный план: `reports/supervisor-architecture-plan-2026-11-22.md`

## 1. Что реализовано

### Supervisor по умолчанию

`python run.py --config config.json` теперь:

1. сразу занимает внешний порт;
2. запускает application worker на внутреннем localhost-порту;
3. отдаёт maintenance-страницу и `/healthz`;
4. после готовности worker проксирует HTTP.

Старый прямой запуск сохранён:

```bash
python run.py --direct --config config.json
```

Internal worker:

```bash
python run.py --worker --internal-port 8001 --config config.json
```

### Maintenance-страница

До готовности приложения:

- `/` — страница «DDS запускается»;
- `/healthz` — `503` + фаза;
- `/api/bootstrap/status` — JSON;
- обычные API — `503`.

Страница показывает:

- фазу;
- elapsed;
- worker alive;
- последние строки startup-лога;
- автоматическое обновление.

### Статус-файл

`DDS_STARTUP_STATUS_FILE`:

```json
{
  "phase": "migration",
  "message": "v16",
  "pid": 1234,
  "started_at": 1795320000,
  "updated_at": 1795320005,
  "ready": false,
  "error": ""
}
```

Запись атомарная, через временный файл и `os.replace`.

### HTTP-proxy

После READY supervisor проксирует GET/POST/PUT/PATCH/DELETE/HEAD
на внутренний порт:

- cookie/заголовки сохраняются;
- SSE-ответы передаются потоком;
- hop-by-hop заголовки удаляются;
- ответы без worker — `502`.

### Сигналы

Supervisor обрабатывает `SIGINT`/`SIGTERM`:

- останавливает HTTP-сервер;
- завершает child;
- при необходимости делает `kill` после timeout.

## 2. Порядок запуска

```text
run.py (supervisor)
  → bind :8000
  → maintenance UI
  → spawn run.py --worker
       → DB preflight (quick_check не блокирует по умолчанию)
       → migration (если нужна)
       → FastAPI lifespan
       → uvicorn :internal
  → supervisor probe /api/healthz
  → READY
  → proxy :8000 → :internal
```

Тяжёлые операции больше не выполняются в процессе, который
владеет внешним портом.

## 3. Тесты

Новые:

- `tests/test_supervisor.py`:
  - статус-файл;
  - health/maintenance до ready;
  - proxy GET/POST после ready;
  - 503 для API до ready;
  - worker alive/status.
- `test_startup_reporter.py`:
  - этапы и heartbeat;
  - progress callback миграции;
  - auto-режим не вызывает `input()`.
- smoke-тесты переведены на `--direct`, чтобы не запускать
  supervisor внутри smoke.

Проверено вручную:

```text
supervisor :8099 → health 200 ready
root 303
login 200
```

Текущий production-процесс:

```text
:8000 → health 200
root 303
login 200
```

## 4. Результат

```text
pytest tests --ignore=tests/benchmarks .... 980 passed, 1 skipped
smoke ..................................... 38 passed
unit/API .................................. 942 passed
ruff ...................................... passed
mypy ...................................... 192 files, strict
import-linter ............................. 5/5 kept
docs ...................................... 0 errors
```

## 5. Ограничения текущего инкремента

- Maintenance-страница показывает статус, но пока не содержит
  кнопок backup/restore/migrate из браузера.
- Application worker запускается как один child; автоматического
  рестарта при падении пока нет.
- Proxy не поддерживает WebSocket.
- Полноценный UI «управление БД до готовности» — следующий шаг.
