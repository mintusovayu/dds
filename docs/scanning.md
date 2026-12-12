# Сканирование и индексация

## Фазы

1. **primary** — обход каталога, хеширование, извлечение текста, запись
   documents/page_text/FTS.
2. **secondary** — метаданные, модули (штампы/таблицы), relation rebuild,
   identifier index.

Primary делает поиск доступным; secondary не блокирует поиск.

## State machine

`ScanStatus`: `idle → running → completed | completed_with_errors |
interrupted | error`.

Терминальные состояния идемпотентны: поздний финализатор не
перезаписывает `interrupted` после stale-recovery.

`scan_state` — авторитетный источник; хранит `scan_id`, phase, status,
owner_id, heartbeat_at, cancel_requested, state_version.

## Lease и heartbeat

- owner получает lease;
- heartbeat обновляется периодически;
- transient DB error heartbeat логируется, но не убивает задачу;
- stale-recovery не прерывает живой lease;
- stale query использует индекс `(status, heartbeat_at)`;
- при старте старые `running` помечаются `interrupted`.

## Отмена

- cooperative cancel через `asyncio.Event`;
- hard `task.cancel()` не используется для штатной отмены;
- pipeline завершает текущий файл/батч и drain writers;
- finalization проверяет `cancel_requested` и не удаляет документы;
- terminal events: `scan.completed` или `scan.cancelled`;
- SSE не должен оставаться без terminal-события.

## Ошибки

`scan_errors`: `EMPTY_FILE`, `CORRUPT`, `ENCRYPTED`, `TOO_BIG`,
`TIMEOUT`, `IO_ERROR`, `INDEX_PLAN_ERROR`.
`MAX_SCAN_ERRORS` ограничивает каскад; ошибки не роняют сервер.

## Прогресс

`ScanProgress`: total/processed/indexed/duplicate/skipped/error,
current_file, stage, elapsed, rate, ETA.
События: `scan.started`, `scan.progress`, `scan.cancel_requested`,
`scan.cancelled`, `scan.completed`, secondary events.

SSE snapshot содержит phase/status/счётчики; terminal event обязателен.
Клиент показывает loading/running/partial/error/completed явно.

## База и batch

- `execute_write_many`/SAVEPOINT для документов;
- `SCAN_COMMIT_INTERVAL=100`;
- `scan.db_write_batch=60s`;
- relation rebuild — chunks 500;
- WAL checkpoint при close;
- один writer; readers — pool.

## Запуск

```bash
python run.py --config config.json
# UI/admin: start scan, cancel scan, status/index refresh
```

Не запускать полное сканирование боевой БД без необходимости.
Эксперименты — отдельная БД + тестовый каталог.
