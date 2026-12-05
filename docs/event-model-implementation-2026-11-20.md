# Event model: реализованные улучшения

Дата: 2026-11-20

## Что изменено

### SSE

`GET /api/scan/progress` теперь:

- подписывается на `scan.started`, `scan.cancel_requested`,
  `scan.cancelled`;
- подписывается на операционные предупреждения:
  `file.processing_failed`, `background_task.failed`, `db.error`,
  `db.query_slow`, `operation.timed_out`, `module.error`;
- создаёт subscription **до** initial snapshot;
- отправляет initial snapshot с `event: scan.snapshot`;
- отдаёт явный `event` во всех payload-ах;
- закрывает поток на `scan.cancelled` и `scan.secondary.completed`.

### Frontend

`sse.js`:

- добавлены `onCancelRequested`, `onCancelled`, `onWarning`;
- явная диспетчеризация по `data.event`.

`scan_monitor.js`:

- отображает «остановка запрошена»;
- отображает «прервано» и обновляет UI state;
- накапливает warnings и показывает `#statusbar-warnings`;
- stage `started` переведён в «старт».

### Статус-бар

Добавлено:

- `#statusbar-db` — только в recovery-режиме;
- `#statusbar-warnings` — только при наличии предупреждений;
- `#statusbar-filters` — единая сводка объект/дисциплина/тип/
  несоответствие вместо четырёх отдельных элементов.

Удалены отдельные `#statusbar-object`, `#statusbar-discipline`,
`#statusbar-type`, `#statusbar-unmatched`.

### Доменные события

Добавлены:

- `BackgroundTaskFailed` — ошибки relation/native/metadata/module
  задач, не привязанные к файлу;
- `DatabaseDegraded` — старт на recovery-БД;
- `DatabaseRecovered` — успешное восстановление original.

`FileProcessingFailed` оставлен только для реальных файлов.

Удалено мёртвое `SearchPerformed` — оно не публиковалось.

### Диагностика

`settings_renderer.js` показывает `subscriber_dropped_total` и
предупреждение при потерях событий шины.

## Проверки

```text
unit/API .... 825 passed
smoke ....... 20 passed
full ........ 845 passed
ruff ........ passed
mypy ........ 160 files
lint ........ 5 kept, 0 broken
format ...... passed
docs ........ Errors: 0
```
