# Планомерное исправление выявленных проблем

Дата: 2026-11-22
Связанный отчёт: `reports/full-db-build-backup-restore-2026-11-22.md`

## 1. Новая раскладка БД

Создан каталог:

```text
database/
├── dds_database_restored_20261120_0208.db
├── ... .db-wal / .db-shm
├── ... .auth.sqlite*
├── ... .scan_commands.sqlite*
├── ... .scan_events.sqlite*
├── ... .leader.lock
├── dds_file_names.db
└── backups/
    ├── dds_backup_20261122_225831.db.xz
    └── ...xz.json
```

`config.json`:

```json
"db_path": "database/dds_database_restored_20261120_0208.db"
```

Backup-каталог теперь автоматически:

```text
database/backups/
```

Экспорт имён по умолчанию также идёт в `database/`
(`SqliteFileNamesExporter._default_directory`).

Проверено:

```text
/healthz → 200
documents → 41 395
schema → 16
```

## 2. Исправленные P1-проблемы

### 2.1. `/api/scan/status` в queue-режиме

Проблема:

```text
scan-worker выполняет скан в отдельном процессе;
web API читал scan_state, который обновлялся только при завершении.
```

Исправление:

- `ScanStatusService` читает последние `scan.progress`,
  `scan.secondary.progress`, `scan.completed` из общего
  `scan_events.sqlite`;
- web-старт передаёт event store в orchestrator;
- добавлен fallback на scan_state/metrics.

Тест:

```text
test_event_store_progress_wins_over_stale_state
```

Теперь API отдаёт актуальный processed/total/stage/ETA, а не
`processed=0`.

### 2.2. Secondary не давал промежуточного прогресса

Исправление:

- `SecondaryScanService` публикует:
  - `metadata_update`;
  - `document_relations` (0 и завершение);
  - `native_files` (0 и завершение);
  - `modules`;
- UI-статус различает эти стадии.

Тест:

```text
test_secondary_emits_stage_progress
```

### 2.3. Финальный статус-бар оставался «неизвестно»

Исправление:

- после `secondary.completed` UI вызывает
  `updateScanStatusHint(true)`;
- при первом открытии, если индекс ещё не рассчитан, выполняется
  один автоматический пересчёт.

Проверено:

```text
Индекс готов · 41395 док. · дубл. 2951
```

## 3. Исправленные P2-проблемы

### 3.1. MuPDF-шум

Проблема: 1 746 строк предупреждений в stderr.

Исправление:

- по умолчанию `PyMuPDF.TOOLS.mupdf_display_warnings(False)`;
- фатальные ошибки остаются;
- для диагностики можно включить:

```bash
DDS_MUPDF_WARNINGS=1
```

### 3.2. Экспорт имён

При наличии `database/` файл `dds_file_names.db` создаётся там,
а не в родительском каталоге.

Тест:

```text
test_default_export_directory_prefers_database
```

## 4. Проблемы, оставленные открытыми

### 4.1. 5 332 документа без текстовых страниц

Это свойство исходных PDF (сканы/изображения), а не сбой кода.
Нужен отдельный OCR/диагностический сценарий. В текущем инкременте
не маскируется и не удаляется.

### 4.2. TQR-реестр

`tqr_registry_path=null`, `tqr_registry_entries=0`.
Пользователь переместил XLSX; для включения реестра нужно указать
новый путь и пересчитать связи.

### 4.3. Медленная TQR-вставка

Один `db.query_slow` 1 229,97 мс на
`INSERT OR REPLACE INTO tqr_resolutions`. Требует батчинга.

## 5. Тесты после исправлений

```text
unit/API .................................. 947 passed
smoke ..................................... 39 passed
bench_fast ................................ 6 passed
bench_slow (1000 PDFs) .................... 1 passed
ruff ...................................... passed
mypy ...................................... 192 files, strict
```

Тесты добавлены для:

- event-store fallback статуса;
- stage-событий secondary;
- экспорта в `database/`;
- существующих регрессий.

## 6. Текущее состояние

```text
http://127.0.0.1:8000/
/healthz → 200 ready
database/dds_database_restored_20261120_0208.db
backup → database/backups/dds_backup_20261122_225831.db.xz
```

Поиск после перемещения БД:

```text
"гидро" → 30 документов
```

## 7. Следующие шаги

1. Настроить TQR-реестр по новому пути.
2. Добавить отчёт/фильтр «документы без текста».
3. Батчить TQR-вставки.
4. Оценить OCR для сканов.
