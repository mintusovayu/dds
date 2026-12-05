# Этап 1 логирования: реализация и проверка

Дата: 2026-11-22
Версия приложения: 1.1.0

## 1. Что реализовано

### 1.1. `run_id` и контекст запуска

Добавлены:

- `dds_core/infrastructure/log_context.py`;
- `ContextVar` с полями:
  ```text
  run_id, app_version, build_hash,
  db_schema_version, db_schema_target, db_id
  ```
- `run_id` генерируется при старте;
- контекст обновляется после инициализации БД;
- `app.state.run_id`, `app.state.build_hash`,
  `app.state.db_schema_version` доступны приложению.

### 1.2. JSONL

`dds_core/infrastructure/log_format.py` содержит `JsonLogFormatter`:

- каждая строка — один JSON-объект;
- `ts` — ISO-8601 с локальным offset;
- `level`, `logger`;
- поля события на верхнем уровне;
- контекст запуска добавляется автоматически;
- пустые `source`, `stage`, `traceback` не пишутся;
- epoch `timestamp` удалён (остался один `ts`);
- plain-text сообщения оборачиваются в `message`;
- полный SQL в WARNING заменяется на `query_preview`.

Пример:

```json
{"event_type":"app.started","source":"Lifespan","stage":"startup","version":"1.1.0","build_hash":"logging-stage1-1.1.0","db_schema_version":15,"db_schema_target":15,"config_path":"config.json","ts":"2026-11-22T14:42:55.566+12:00","level":"INFO","logger":"dds.events","run_id":"9f0633bd-9ad7-4f21-b4ac-de82eb3834d3","app_version":"1.1.0","db_id":"dds_database_restored_20261120_0208.db"}
```

### 1.3. HTTP-уровни

`http.request_completed`:

```text
2xx/304           → DEBUG
4xx               → WARNING
5xx               → ERROR
duration >= 1000  → WARNING
```

При уровне INFO обычные 2xx больше не засоряют основной лог.
`event_types_for_level` сохраняет HTTP-событие при WARNING/ERROR,
чтобы 401/5xx не терялись на этапе подписки.

### 1.4. Структурированные ошибки

Добавлено событие:

```json
{
  "event_type": "scan.batch_lost",
  "scan_id": 7,
  "batch_size": 500,
  "duration_ms": 120000,
  "error_type": "TimeoutError",
  "error_message": "...",
  "run_id": "..."
}
```

`FileProcessingFailed` дополнен:

- `file_size`;
- `error_code`;

`DatabaseQuerySlow` дополнен:

- `query_hash`;
- `query_preview`;
- `params_count`;
- полный `query` оставлен для DEBUG.

### 1.5. Разделение логов

Поддержан `DDS_LOG_FILE`.

Smoke-тесты получают отдельный файл:

```text
<smoke resources>/dds-smoke.log
```

Production по умолчанию пишет в `dds.log`.

## 2. Изменённые/новые файлы

```text
dds_core/infrastructure/log_context.py     новый
dds_core/infrastructure/log_format.py      новый
dds_core/infrastructure/logging_subscriber.py
dds_core/infrastructure/sqlite_adapter.py
dds_core/domain/events.py
dds_core/application/scan_extract_worker.py
dds_web/bootstrap/config_runtime.py
dds_web/bootstrap/startup.py
dds_web/lifespan.py
tests/test_log_format.py                   новый
tests/test_version_logging.py
tests/test_logging_setup.py
tests/smoke/conftest.py
```

## 3. Проверка JSONL в работающем приложении

Запуск:

```bash
DDS_LOG_FILE=/home/amin/workspace/dds/dds-stage1.log \
DDS_BUILD_HASH=logging-stage1-1.1.0 \
.venv/bin/python run.py --config config.json
```

Проверка:

```python
import json
for line in open("dds-stage1.log", encoding="utf-8"):
    json.loads(line)
```

Результат:

- все строки — валидный JSON;
- `app.started` содержит `run_id`, `app_version`, `build_hash`,
  `db_schema_version`, `db_schema_target`;
- `source`/`stage` присутствуют только у событий, где заполнены;
- обычные HTTP 2xx при INFO не пишутся.

## 4. Тесты

Новые/обновлённые:

- `test_json_formatter_produces_one_json_line_with_context`;
- `test_plain_message_wrapped_as_json`;
- `test_http_event_levels_are_dynamic`;
- `test_http_completed_remains_subscribed_at_warning`;
- `test_scan_batch_lost_is_structured`;
- `test_slow_sql_warning_uses_preview`;
- обновлён `test_configure_dds_logging_writes_child_records`
  (проверяет JSON-парсинг файла);
- обновлён `test_startup_passes_database_schema_version_to_event`.

Итог:

```text
pytest tests --ignore=tests/benchmarks .... 980 passed
smoke ..................................... 38 passed
unit/API .................................. 942 passed
ruff ...................................... passed
mypy ...................................... 192 files, strict
import-linter ............................. 5/5 kept
docs ...................................... 0 errors
```

## 5. Что осталось на следующие этапы

- `user`/`role`/`auth_reason` в HTTP-событиях;
- отдельный access-лог (сейчас 2xx просто DEBUG);
- полноценная причина `IndexPlanBuildError` отдельным полем;
- автоматическая проверка отсутствия секретов в логе;
- `db_id` в новых записях (исправлен fallback пути);
- этапы 2–5 из общего плана.
