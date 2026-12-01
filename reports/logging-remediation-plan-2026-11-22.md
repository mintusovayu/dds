# План доработки логирования и исправления выявленных проблем DDS

Дата: 2026-11-22
Основание:

- `reports/target-log-analysis-2026-11-22.md`;
- `reports/logging-quality-analysis-2026-11-22.md`;
- 15 целевых сессий, 643 ERROR и 748 WARNING;
- текущая версия приложения 1.1.0.

## 1. Цель

Сделать логи пригодными для доказательного разбора инцидентов и
устранить причины, обнаруженные в логе:

1. потеря 46 000 планов при `flush`;
2. запросы к FTS длительностью до 600 с;
3. таймауты `index.refresh`, `search.query`, `scan.extract`;
4. повторяющиеся ошибки 47 файлов;
5. невозможность связать события с запуском/версией;
6. шум HTTP 2xx и смешение JSON/текста;
7. проблемы 401/409/404 на фронтенде.

## 2. Принципы

- Сначала — наблюдаемость, затем оптимизация: без корректных полей
  нельзя доказать эффект исправлений.
- Один инцидент должен восстанавливаться по `run_id` и `correlation_id`.
- Ошибки должны быть структурированными, а не текстовыми.
- В INFO — только значимые события; HTTP 2xx — в DEBUG/access-лог.
- Секреты, пароли и содержимое документов в лог не попадают.
- Каждое изменение схемы БД — через миграцию, с backup и тестом.
- Каждый этап завершается тестами и измеримым критерием приёмки.

## 3. Текущее состояние

### Что уже есть

- `APP_VERSION = 1.1.0`;
- `app.started` содержит `version`, `build_hash`,
  `db_schema_version`, `db_schema_target`;
- структурированные события жизненного цикла, сканирования, файлов,
  БД, HTTP, таймаутов и координатных аномалий;
- ротация `10 МБ × 5`;
- `run_id` пока отсутствует;
- часть сообщений `dds.scan_pipeline` — plain text;
- HTTP 2xx пишется в INFO;
- полный SQL пишется в WARNING;
- smoke-тесты и production используют один `dds.log`.

### Ограничение текущего лога

В целевом логе 15 разных запусков, но все `app.started` имеют
`version=1.0.0` и не содержат версии БД. Поэтому нельзя доказать,
какая сборка/схема дала конкретный сбой. Это исправляется в
этапе 1.

## 4. Этап 0. Фиксация baseline и ADR

**Срок: 0.5 дня. Зависимостей нет.**

Задачи:

1. Сохранить текущий `dds.log` и отчёты как baseline.
2. Зафиксировать набор команд анализа:
   ```bash
   jq -c 'select(.level=="ERROR")' dds.log
   jq -c 'select(.event_type=="db.query_slow" and .duration_ms>10000)' dds.log
   ```
   (после перехода на JSONL).
3. Создать ADR:
   - формат логов и `run_id`;
   - миграция схемы БД для FTS-маппинга;
   - политика batch-записи.
4. Согласовать пороги приёмки из раздела 9.

Критерий: ADR принят, baseline зафиксирован, тестовые команды
воспроизводимы.

## 5. Этап 1. Фундамент логирования

**Срок: 1.5–2 дня. Зависит от этапа 0. Приоритет P0.**

### 1.1. `run_id` и контекст

Файлы:

- новый `dds_core/infrastructure/log_context.py`;
- `dds_web/bootstrap/startup.py`;
- `dds_core/infrastructure/logging_subscriber.py`.

Задачи:

1. Генерировать `run_id` (UUID) до создания компонентов.
2. Хранить контекст в `ContextVar`:
   ```text
   run_id, app_version, build_hash,
   db_schema_version, db_schema_target, db_id
   ```
3. Обновлять `db_schema_version` после startup/миграции.
4. В `LoggingSubscriber.handle_event` добавлять контекст в каждый
   JSON-payload.
5. Убедиться, что `app.started` публикуется уже с полным контекстом.
6. Добавить `run_id` в `app.stopping` и `app.stopped`.

Критерий: 100% записей `dds.events` содержат `run_id`.

### 1.2. Чистый JSONL

Файлы:

- `dds_web/bootstrap/config_runtime.py`;
- новый форматтер `JsonLogFormatter`;
- тесты логирования.

Задачи:

1. Убрать текстовый префикс
   `asctime | LEVEL | logger |`.
2. Писать одну JSON-строку:
   ```json
   {
     "ts": "2026-11-22T14:24:20.361+12:00",
     "level": "INFO",
     "logger": "dds.events",
     "event_type": "scan.completed",
     "run_id": "...",
     "app_version": "1.1.0",
     "build_hash": "...",
     "db_schema_version": 15,
     "scan_id": 8,
     "status": "completed_with_errors"
   }
   ```
3. Для plain-text сообщений писать:
   ```json
   {"ts":"...","level":"INFO","logger":"dds.scan_pipeline","message":"..."}
   ```
4. Убрать дублирующий `timestamp` внутри `event`; оставить один
   `ts` с timezone.
5. Перевести `dds.scan_pipeline` на структурированные события
   либо на поле `message`.

Критерий: 100% строк парсятся `json.loads`/`jq`; нет строк с
текстовым префиксом.

### 1.3. Уровни HTTP

Файлы:

- `dds_web/http_observability.py`;
- `LoggingSubscriber`.

Задачи:

1. Для `http.request_completed` выбирать уровень по статусу:
   ```text
   2xx/304 → DEBUG
   4xx    → WARNING
   5xx    → ERROR
   duration > 1000 ms → WARNING
   ```
2. Вынести access-лог в отдельный `dds-access.log` (опционально).
3. Добавить поля:
   - `route` (шаблон, без query);
   - `user`, `role` (если есть сессия);
   - `auth_status`/`auth_reason`;
   - `request_id`.
4. Не логировать query string, cookies, пароли.

Критерий: число INFO-записей HTTP 2xx снижается ≥90%; 401/409
можно найти без regex.

### 1.4. Структурированные ошибки

Файлы:

- `dds_core/domain/events.py`;
- `dds_core/application/scan_batch_writer.py`;
- `dds_core/application/scan_pipeline.py`;
- `dds_core/application/index_plan_builder.py`;
- `dds_core/infrastructure/sqlite_adapter.py`.

Задачи:

1. Новое событие `scan.batch_lost`:
   ```json
   {
     "event_type": "scan.batch_lost",
     "scan_id": 5,
     "batch_size": 500,
     "duration_ms": 120002,
     "error_type": "TimeoutError",
     "error_message": "...",
     "run_id": "..."
   }
   ```
2. Для `file.processing_failed` добавить:
   - `file_size`;
   - `stage`;
   - `error_code`;
   - `traceback` только если непустой.
3. Для `IndexPlanBuildError` сохранять исходное исключение
   (`cause`) и его сообщение.
4. Для `db.query_slow`:
   - `operation`;
   - `query_hash`;
   - `query_preview` (≤300 символов);
   - `params_count`;
   - полный SQL — только DEBUG.
5. Для `operation.timed_out` добавить `run_id`, `scan_id`/`doc_id`.
6. Для `DatabaseError` — `operation` и `db_schema_version`.

Критерий: потеря пачки и причина ошибки файла восстанавливаются
из одной JSON-строки без plain-text.

### 1.5. Убрать шум

- Удалить пустые `source`/`stage` из сериализации или заполнять.
- Не логировать пустой `traceback`.
- Убрать дублирующие plain-сообщения `scan_pipeline` там, где уже
  есть структурированное событие.
- 404 `favicon`/`apple-touch-icon` — добавить файлы или не логировать.
- `dbstat`-ошибки — оставить подавление.

### 1.6. Разделение логов

- Добавить `DDS_LOG_FILE` и/или `dds.log_file`.
- Smoke-тесты — в отдельный `dds-smoke.log`.
- Не смешивать production и test в одном файле.
- Оставить ротацию 10 МБ × 5; проверить, что при DEBUG HTTP
  хватает retention.

### 1.7. Тесты логирования

Добавить:

- `tests/test_log_format.py`:
  - каждая строка JSON;
  - `run_id` во всех событиях;
  - `ts` с timezone;
  - нет пустых `source`/`stage`;
  - plain message допустим только как `message`.
- `tests/test_log_http_levels.py`:
  - 200→DEBUG, 401→WARNING, 500→ERROR, slow→WARNING.
- `tests/test_log_scan_batch_lost.py`.
- `tests/test_log_sql_privacy.py`:
  - нет параметров/секретов;
  - SQL preview ограничен.
- `tests/test_log_smoke_separation.py`.
- Проверка `jq`-команд в CI.

## 6. Этап 2. Стабильность сканирования

**Срок: 2–3 дня. Зависит от этапа 1. Приоритет P0.**

### 2.1. Batch-flush

Файлы:

- `dds_core/application/scan_batch_writer.py`;
- `dds_core/application/scan_pipeline.py`;
- `dds_core/domain/config.py`.

Задачи:

1. Ввести `SCAN_BATCH_SIZE` (предложение: 100–200) отдельно от
   `SCAN_COMMIT_INTERVAL`.
2. Начать с 100; измерить время записи на целевом диске.
3. Пересмотреть `scan.db_write_batch` (60 с) после замера.
4. При таймауте:
   - не запускать второй поток параллельно с незавершённым первым;
   - дождаться/отменить первую запись;
   - разбить пачку и повторить;
   - только после этого фиксировать `scan.batch_lost`.
5. Сохранить идемпотентность по `doc_id`.
6. Добавить метрики: `batch_size`, `duration_ms`, `success`, `lost`.

### 2.2. Один скан одновременно

- API `POST /scan/start` — быстрый `409` с `Retry-After`.
- UI — disabled-кнопка и сообщение «сканирование уже идёт».
- Не ретраить `scan/start` каждые несколько секунд.
- Логировать `scan_id`, `run_id`, `status`.

### 2.3. Тесты

- synthetic slow indexer (задержка > timeout);
- split-and-retry;
- idempotent write;
- no lost plans;
- one concurrent scan;
- 409 response and UI state;
- benchmark: 10 000 plans на тестовой БД.

### Критерий

На тестовом каталоге 157 тыс. файлов:

```text
lost batches = 0
duplicate writes = 0
scan status = completed / completed_with_errors
```

## 7. Этап 3. Производительность БД

**Срок: 3–4 дня. Зависит от этапа 2. Приоритет P0.**

### 3.1. FTS `doc_id IN (...)`

Проблема: `doc_id` в FTS5 не индексируется, запрос сканирует
виртуальную таблицу; максимум 599 с.

Файлы:

- `dds_core/infrastructure/fts5_search_backend.py`;
- `dds_core/infrastructure/database.py`;
- миграция схемы.

Задачи:

1. Добавить обычную таблицу:
   ```sql
   CREATE TABLE text_index_doc_map (
       rowid INTEGER PRIMARY KEY,
       doc_id TEXT NOT NULL
   );
   CREATE INDEX idx_text_index_doc_map_doc_id
       ON text_index_doc_map(doc_id);
   ```
2. Заполнять её при вставке/удалении FTS-строк.
3. Переписать выборку `rowid, doc_id` на JOIN/IN по обычной таблице.
4. Миграция schema v15 → v16 с backfill порциями.
5. Backup БД перед миграцией.
6. `EXPLAIN QUERY PLAN` должен показывать поиск по индексу, не
   `SCAN text_index_fts`.

Критерий: p95 < 1 с, max < 5 с на целевом объёме.

### 3.2. Семейства документов

Файлы:

- `dds_core/infrastructure/database.py`;
- `sqlite_document_relation_repository.py`;
- `document_relation_builder.py`.

Задачи:

1. Проверить индексы `document_family_members(doc_id)` и
   `(family_id, doc_id)`.
2. Переписать `LEFT JOIN ... WHERE m.doc_id IS NULL` на
   `NOT EXISTS`/анти-join с индексом.
3. Кэшировать результат refresh.
4. Тест плана запроса и p95.

### 3.3. `index.refresh`

- Сделать инкрементальный refresh по `updated_at`/dirty-флагам.
- Не запускать полный пересчёт на каждый `GET /api/index/status`.
- Кэш TTL и фоновая задача.
- `504` заменить на `202 + status_url`, если пересчёт долгий.
- Критерий: `/api/index/status` < 5 с, refresh < 60 с.

### 3.4. Identifier search

Файлы:

- `sqlite_identifier_repository.py`;
- `search_engine.py`.

Задачи:

1. Для точного skeleton — индекс (уже есть).
2. Для префикса — `LIKE 'prefix%'` вместо `%fragment%`, где возможно.
3. Для trigram-fallback ограничить кандидатов и время.
4. При timeout — вернуть пустой/частичный результат с
   предупреждением, не 30-секундный 504.
5. Тест запроса `A9PKS300-0000` и p95.

### 3.5. Тесты и бенчмарки

- SQL plan assertions;
- benchmark на копии целевой БД;
- migration test v15→v16;
- rollback test;
- search latency test;
- index refresh test.

## 8. Этап 4. Данные, HTTP и UI

**Срок: 1 день. Можно параллельно с этапом 3.**

### 4.1. 47 проблемных файлов

- 34 × >500 МБ — решение: исключить или поднять лимит после
  теста памяти; по умолчанию оставить лимит.
- 12 × 0 байт — заменить/удалить.
- 1 × повреждённый PDF — заменить.
- Добавить отчёт `scan_file_issues` с категориями и количеством,
  не писать 23 одинаковых ERROR на каждый скан; агрегировать.

### 4.2. 401

- В `settings_api.js`/`settings.js` обрабатывать 401:
  - остановить polling;
  - очистить состояние;
  - перейти на `/login`.
- Не показывать 401 как «ошибку отчёта».

### 4.3. 409

- Быстрый ответ с `Retry-After`;
- UI: disabled scan button + текст «уже выполняется»;
- не ретраить `scan/start` автоматически.

### 4.4. 404

- Добавить `favicon.ico` и `apple-touch-icon.png` в static;
- либо отключить логирование этих путей.

### 4.5. 500/504

- 500 render — проверить наличие render-worker в deployment;
- 504 — показать понятный статус и не блокировать UI;
- health-check `render-worker` и `/api/index/status`.

## 9. Этап 5. Версионность и выпуск

**Срок: 1 день.**

- `APP_VERSION` = 1.2.0 (следующий релиз после 1.1.0).
- `build_hash` в `app.started` и всех событиях.
- `db_schema_version` фактическая/целевая.
- `run_id` во всех событиях.
- `db_id` (хеш/идентификатор файла, без секретов).
- При выпуске:
  1. backup БД;
  2. миграция v15→v16;
  3. smoke;
  4. проверка `jq` и `run_id`;
  5. откат при ошибке.

## 10. Критерии приёмки

### Логи

```text
JSONL-парсинг ................ 100%
run_id во всех dds.events .... 100%
app.started с version/build/db 100%
HTTP 2xx в INFO .............. снижение ≥90%
plain-text scan-сообщения .... 0
пустые source/stage .......... 0
потеря пачки в структуре ..... 100%
```

### Сканирование

```text
lost batches ................. 0 на 157k тесте
duplicate writes ............. 0
concurrent scans ............. 1
scan status .................. completed / completed_with_errors
```

### БД

```text
FTS doc_id query p95 ......... < 1 с
FTS doc_id query max ......... < 5 с
index/status ................. < 5 с
search timeout ............... 0
index.refresh ................ < 60 с
```

### Данные/UI

```text
неизвестные файловые ошибки .. 0 (только согласованный список)
401 polling .................. остановлен
409 response ................. < 1 с
404 favicon .................. 0
```

## 11. Порядок работ

```text
Неделя 1
  Пн:   этап 0 + ADR
  Вт:   этап 1.1–1.2
  Ср:   этап 1.3–1.7
  Чт:   этап 2.1–2.2
  Пт:   тесты этапа 2

Неделя 2
  Пн:   этап 3.1 + миграция v16
  Вт:   этап 3.2–3.3
  Ср:   этап 3.4–3.5
  Чт:   этап 4
  Пт:   этап 5, полный прогон, выпуск
```

## 12. Риски и откат

| Риск | Мера |
|---|---|
| Смена формата логов ломает парсеры | переходный режим `DDS_LOG_FORMAT=jsonl|text`, ADR, обновление скриптов |
| Миграция FTS повреждает БД | backup, миграция в транзакции, тест v15→v16, rollback-скрипт |
| Уменьшение batch замедляет скан | benchmark, конфигурируемый размер |
| Ретрай после timeout дублирует запись | idempotent `doc_id`, отдельный тест |
| 429/409 мешают оператору | Retry-After и явный статус, не бесконечный retry |
| Логи растут при DEBUG HTTP | отдельный access-лог и retention |

## 13. Что уже сделано

- `APP_VERSION = 1.1.0`;
- FastAPI version;
- `app.started` с `build_hash`, `db_schema_version`, `db_schema_target`;
- тесты `tests/test_version_logging.py`;
- анализ 15 сессий и полный CSV 47 файлов.

Следующий шаг — этап 1: `run_id`, JSONL и структурированные
`scan.batch_lost`/SQL-события.
