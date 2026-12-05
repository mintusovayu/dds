# Аудит панели статуса и синхронизации

Дата: 2026-11-29
Статус: аудит выполнен, несогласованности исправлены

## 1. Состав панели

| Элемент | Источник | Синхронизация |
|---|---|---|
| `statusbar-connection` | `connection_monitor.js` | ping `/api/healthz` 15 с, перехват fetch, SSE в title |
| `statusbar-scan` | SSE `/api/scan/progress` + `/api/scan/status` + `/api/index/status` | settings scan, index refresh, fallback |
| `statusbar-operation` | `document_card.js` | экспорт/скачивание карточки |
| `statusbar-db` | шаблон `database_mode=recovery` | статический recovery-режим |
| `statusbar-query` | `/api/search` через `updateSearchStatus` | поиск |
| `statusbar-filters` | `appliedFilters` | фильтры/режимы поиска |
| `statusbar-results-count` | `/api/search.total` + `/api/scan/status.documents` | поиск + стартовый счётчик |
| `statusbar-warnings` | SSE warning-события | scan warnings |
| user/logout | сессия | статический |

## 2. Найденные и исправленные несогласованности

### 2.1 Скрытые элементы были видны

`.status-bar__item { display: inline-flex; }` перекрывал HTML-атрибут
`hidden`. Поэтому `⚠ 0` и `statusbar-operation` показывались всегда.

Исправлено:

```css
.status-bar__item[hidden] {
    display: none !important;
}
```

### 2.2 Автоматический тяжёлый refresh после secondary

`onSecondaryCompleted` вызывал:

```js
updateScanStatusHint(true);
```

Это запускало полный обход 157k файлов после каждого скана.
Теперь показывается кэш, refresh выполняется только по клику.

### 2.3 Клик по индексу во время сканирования

Клик по статус-бару во время scan запускал `/api/index/status?refresh=true`,
получал 409 и писал невнятное «обновление не завершено».

Теперь клик во время scan сразу показывает:

```text
Сканирование: идёт сканирование — пересчёт индекса недоступен
```

### 2.4 Синхронизация с настройками

Добавлены:

- `index_refresh_running` в `/api/scan/status`;
- `refreshing` в `/api/index/status`;
- `409` в `/api/scan/start` во время refresh;
- отключение кнопки запуска и polling настроек.

### 2.5 Счётчик документов и фильтры

- при загрузке `Документов: 154060`, а не `—`;
- в `statusbar-filters` отображаются `file_name`, `FD`, `AS`, `TQR`,
  `только новые`, сортировка;
- при ошибке поиска статус запроса/фильтров обновляется.

### 2.6 SSE-цикл

`connect()` больше не сбрасывает `_reconnectAttempts`; backoff
работает, завершённый скан отключает SSE. Подробно:
`reports/status-bar-cycle-fix-2026-11-29.md`.

## 3. Проверки

```text
unit/API .......................... 1082 passed, 1 skipped
smoke/Playwright .................. 61 passed
ruff .............................. passed
mypy .............................. 218 files, strict
Markdown links .................... 180 files OK
```

Добавлены smoke-тесты:

```text
test_start_scan_disabled_while_index_refresh
test_hidden_status_items_are_really_hidden
test_sse_error_settles_to_index_status
```

## 4. Release

```text
dist/dds-1.1.23.zip
SHA-256: 76423054503b7b8f291b25401ad04e8ad520e92c1236c37b3fc95dfa4f690a91
files: 214
verify: OK
```

Release загружен:

```text
D:\doc\DDS_CUTOVER\dds-1.1.23.zip
```

Target онлайн, но `C:\DDS\app` недоступен; production изменится
после ручного deploy.
