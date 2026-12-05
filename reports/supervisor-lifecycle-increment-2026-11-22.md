# Supervisor: lifecycle, restart и maintenance-действия

Дата: 2026-11-22
Предыдущий инкремент: `reports/supervisor-implementation-2026-11-22.md`

## 1. Что добавлено

### Автоматический перезапуск worker

Supervisor теперь перезапускает application worker при падении:

```text
1 с → 2 с → 4 с → 8 с → 16 с → 30 с
```

- максимум `DDS_SUPERVISOR_MAX_RESTARTS` (по умолчанию 5);
- после исчерпания — фаза `failed`, ошибка в статусе;
- при успешном READY счётчик перезапусков сбрасывается.

### Ручной перезапуск

```text
POST /api/bootstrap/retry
```

- доступен с localhost;
- при заданном `DDS_SUPERVISOR_ACTION_TOKEN` требуется header:

```text
X-DDS-Supervisor-Token: <token>
```

Ответ:

```json
{"message": "Перезапуск application worker запрошен."}
```

### Maintenance UI

На странице появилась кнопка:

```text
Перезапустить worker
```

Она вызывает `/api/bootstrap/retry`.

### Статус

В `/api/bootstrap/status` добавлены:

```json
{
  "restart_count": 1,
  "next_restart_in_seconds": 2.0,
  "worker_alive": true
}
```

## 2. Проверка вручную

Текущий процесс:

```text
GET /healthz                  → 200 ready
POST /api/bootstrap/retry     → 202
```

После retry:

```text
worker_pid изменился
health снова 200
```

## 3. Тесты

Новые:

- `test_retry_endpoint_from_localhost`;
- `test_retry_endpoint_requires_token_for_remote`;
- `test_restart_delay_backoff`;
- проверка статуса и maintenance.

Результат:

```text
pytest tests --ignore=tests/benchmarks .... 980 passed, 1 skipped
smoke ..................................... 38 passed
unit/API .................................. 942 passed
ruff ...................................... passed
mypy ...................................... 192 files, strict
import-linter ............................. 5/5 kept
docs ...................................... 0 errors
```

## 4. Ограничения

- Кнопки backup/restore/migrate из maintenance-страницы ещё не
  реализованы.
- При заданном action-token кнопка в браузере не знает токен;
  сейчас это административный API/локальный сценарий.
- Proxy не поддерживает WebSocket.
