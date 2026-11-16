# ADR-011: Scan Diagnostics & Metrics

| Поле | Значение |
|---|---|
| Дата | 2026-11-17 |
| Автор | mintusovayu |
| Статус | accepted |
| Supersedes | — |
| Superseded-by | — |
| Связанные ADR | ADR-004 (ProcessTaskRunner), ADR-009 (Scan error report) |
| Фаза внедрения | 11 |

---

## Контекст

ADR-009 ввёл таблицу `scan_errors`, но для анализа больших выборок
данных недостаточно:

- нет номера страницы и типа исключения — нельзя отличить сбой
  одной страницы от сбоя документа и сгруппировать причины;
- нет длительности обработки файла, размера файла и номера попытки;
- ошибки страниц, которые `build_index_plan_result` пропускает,
  сейчас только логируются и не попадают в отчёт;
- метрики производительности (длительности этапов, скорость,
  p50/p95 обработки файла, объём) есть только в логах и теряются
  при ротации.

Для точечной работы над «непрочитанными» файлами нужен
накапливаемый пул структурированных ошибок и метрик на большой
выборке (в идеале — вся база), с последующим анализом.

---

## Альтернативы

### Альтернатива 1: только логи

**Плюсы.** Ноль изменений схемы.
**Минусы.** Ротация, нет запросов/группировок, нет per-page.
**Итог.** Отклонена.

### Альтернатива 2: JSON-артефакты на сканирование

**Плюсы.** Гибко, не требует миграции.
**Минусы.** Нет SQL-аналитики, ручная сборка, риск рассинхронизации.
**Итог.** Отклонена для ошибок; для метрик допустима как дополнение,
но основным хранилищем выбрана БД.

### Альтернатива 3: расширить `scan_errors` + таблица `scan_metrics`

**Плюсы.** SQL-аналитика, группировки по коду/типу/странице,
история по сканам, совместимо с ADR-009.
**Минусы.** Миграция v9, дополнительные записи.
**Итог.** Принята.

---

## Решение

Миграция **v9**:

1. `scan_errors` дополняется колонками:
   - `page_number INTEGER` — страница (NULL для ошибки документа);
   - `error_type TEXT NOT NULL DEFAULT ''` — класс исключения;
   - `attempt INTEGER NOT NULL DEFAULT 1`;
   - `duration_ms REAL NOT NULL DEFAULT 0`;
   - `file_size INTEGER NOT NULL DEFAULT 0`.
2. Создаётся `scan_metrics`:

```sql
CREATE TABLE scan_metrics (
    metric_id INTEGER PRIMARY KEY AUTOINCREMENT,
    scan_id INTEGER NOT NULL,
    stage TEXT NOT NULL,
    duration_ms REAL NOT NULL,
    files INTEGER NOT NULL DEFAULT 0,
    errors INTEGER NOT NULL DEFAULT 0,
    bytes INTEGER NOT NULL DEFAULT 0,
    avg_file_ms REAL,
    p50_file_ms REAL,
    p95_file_ms REAL,
    details TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (scan_id) REFERENCES scan_state(scan_id) ON DELETE CASCADE
);
```

Доменные модели: `PageError`, `ScanMetrics`; контракт
`IScanMetricsRepository`; реализация `SqliteScanMetricsRepository`.

`build_index_plan_result` собирает `PageError` для сбойных страниц
и возвращает их в `IndexPlanResult.page_errors`; при частичном
успехе план сохраняется, при полном сбое — `INDEX_PLAN_ERROR`.

`ScanPipeline`:

- записывает ошибки страниц/документов с `page_number`,
  `error_type`, `attempt`, `duration_ms`, `file_size`;
- измеряет длительности этапов и каждого файла;
- в конце (включая `ERROR`/`INTERRUPTED`) best-effort пишет строки
  `scan_metrics` для этапов `directory_scan`, `hashing`,
  `extracting`, `writing`, `total` (avg/p50/p95 по файлам).

API (admin-only): `GET /api/scan/{scan_id}/metrics` — список метрик
сканирования. UI показывает метрики в панели «Сканирование» как
дополнительную диагностику.

Инварианты:

- запись диагностики/метрик не влияет на статус и счётчики скана;
- сбой записи метрик логируется, но не прерывает скан;
- `scan_errors`/`scan_metrics` удаляются вместе со `scan_state`
  (FK CASCADE);
- SQL — только в infrastructure-репозиториях.

---

## Последствия

### Положительные

- Пул ошибок пригоден для анализа: группировка по `error_code`,
  `error_type`, этапу, странице, размеру файла.
- Метрики сохраняются между сканами и доступны через API.
- Можно оценивать p50/p95 и стоимость этапов на большой выборке.

### Отрицательные

- Миграция v9 и рост БД (диагностика + метрики).
- Дополнительные записи на error-path и в конце скана.

### Известные ограничения

- `duration_ms` для файла включает извлечение в subprocess, но не
  учитывает время ожидания в очереди.
- Метрики process-per-task (fork/IPC) отдельно не выделяются;
  при необходимости добавляются как `details`.
- Для полного анализа нужен прогон на реальном корпусе РД.

---

## Результаты первого прогона

Полный диагностический прогон на 44 346 PDF (2026-11-17) и
найденные дефекты описаны в
`docs/scan-diagnostics-2026-11-17.md`. Итог: 41 395 уникальных
документов, 148 131 страница, **0 ошибок чтения**; устранены
FTS-деградация удаления по `doc_id`, stderr-pipe deadlock и
дедлок при потере flush.

## Ссылки

- `dds_core/domain/models.py`, `dds_core/domain/index_plan.py`,
  `dds_core/domain/interfaces.py`,
  `dds_core/infrastructure/database.py`,
  `dds_core/infrastructure/sqlite_scan_error_repository.py`,
  `dds_core/infrastructure/sqlite_scan_metrics_repository.py`,
  `dds_core/application/index_plan_builder.py`,
  `dds_core/application/scan_pipeline.py`,
  `dds_web/api.py`.
- ADR-004, ADR-009.
