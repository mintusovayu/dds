# Supervisor: maintenance UI, actions, WebSocket

Дата: 2026-11-22
Предыдущий инкремент: `reports/supervisor-lifecycle-increment-2026-11-22.md`

## 1. Maintenance UI

Добавлены:

- поле `action token`;
- кнопка «Перезапустить worker»;
- кнопка «Перезапустить с миграцией»;
- кнопка «Создать backup»;
- список backup и кнопка «Восстановить backup»;
- отображение результата действия.

Endpoints:

```text
GET  /api/bootstrap/backups
POST /api/bootstrap/backup
POST /api/bootstrap/restore
POST /api/bootstrap/retry
POST /api/bootstrap/migrate
```

Действия защищены:

- localhost; или
- заголовком:
  ```text
  X-DDS-Supervisor-Token: <DDS_SUPERVISOR_ACTION_TOKEN>
  ```

## 2. Backup/restore

- backup выполняется фоновым действием supervisor;
- используется `create_compressed_backup` (SQLite backup API + xz);
- restore проверяет backup по списку валидных кандидатов;
- перед restore worker останавливается;
- после restore worker перезапускается;
- во время restore автоматический рестарт подавлен, чтобы не
  заменить БД параллельно.

Список backup для UI — быстрый (метаданные файлов), полная
валидация выполняется при restore.

## 3. Причина падения

Supervisor сохраняет:

```json
{
  "last_crash_error": "Application worker завершился с кодом 1",
  "last_crash_exit_code": 1,
  "crash_history": [
    {"exit_code": 1, "at": "...", "error": "..."}
  ]
}
```

Причина не стирается при следующем старте worker и отображается
на maintenance-странице.

## 4. WebSocket

Добавлен туннель:

```text
client WebSocket → supervisor:8000 → worker:internal
```

- handshake пробрасывается;
- байты передаются двунаправленно;
- поддержаны закрытие/half-close;
- до READY — `503`.

Тест:

```text
test_websocket_proxy_tunnel
```

## 5. Проверки

```text
pytest tests --ignore=tests/benchmarks .... 980 passed, 1 skipped
smoke ..................................... 38 passed
unit/API .................................. 942 passed
ruff ...................................... passed
mypy ...................................... 192 files, strict
import-linter ............................. 5/5 kept
docs ...................................... 0 errors
```

Новые тесты:

- backup action;
- restore validation;
- migrate endpoint;
- action token;
- WebSocket tunnel;
- crash cause fields/backoff.

## 6. Бенчмарки

Ранее `--ignore=tests/benchmarks` использовался осознанно:
это отдельный performance-suite, а не correctness-тесты.

Он требует:

- `pytest-benchmark`;
- генерацию датасетов PDF/FTS;
- baseline;
- существенное время (slow: ~2 мин/раунд × 3, 1000 PDF).

Сейчас выполнены отдельно:

```text
bench_fast.py  6 passed (22.1 s)
bench_slow.py  1 passed (55.8 s, 1000 PDFs)
```

Fast benchmark результаты:

```text
search_query         median ~90.8 ms
render_page_a4       median ~124.8 ms
render_page_a1       median ~192.4 ms
word_index_small     median ~1.00 ms
highlights_500       median ~0.47 ms
fork_latency         median ~29.3 ms
```

Slow full:

```text
scan_full (1000 PDFs)  median 16.887 s
```

## 7. Ограничения

- restore требует выбора backup; UI показывает быстрый список,
  полная валидация — в момент восстановления;
- action token в UI не сохраняется в открытом виде;
- benchmark baseline-сравнение запускается отдельным workflow,
  а не в обычном unit-прогоне.
