# Phase E: структурные изменения

Дата: 2026-12-02
Версия: 1.1.88
Основание: [Phase E execution](../phaseE-execution-2026-12-02.md)

Цель — показать положительные структурные сдвиги Phase E:
стабильный search state, chip→search, hidden-aware polling,
metadata cache.

## 1. Search state: до/после

![Search state](diagrams/search-state-before-after.png)

### До

```text
innerHeight
 → autoFetchLimit() 24…200
 → fitResultsToViewport()
 → resultsPerPage = keep
```

Offset/total зависели от высоты окна; строки удалялись после рендера.

### После

```text
PAGE_SIZE = 24
 → SearchRequestState {query, filters, page, pageSize, requestId, sort}
 → requestId + AbortController
 → stable offset/total
```

Положительный эффект:

- pagination стабильна;
- один запрос — один offset;
- stale response отбрасывается по `requestId`;
- viewport больше не меняет page size.

## 2. Chip removal

![Chip removal](diagrams/chip-removal.png)

### До

```text
chip click → clearFilter → render UI
```

Таблица показывала старый applied snapshot.

### После

```text
chip click → clearFilter → performSearch(query, 1)
```

Положительный эффект:

- таблица и чипы согласованы;
- удаление фильтра сбрасывает страницу на 1;
- новый запрос отменяет предыдущий.

## 3. SSE / polling

![SSE polling](diagrams/sse-polling.png)

- один `SSEModule` / EventSource;
- `lastEventId` при reconnect;
- polling — только fallback;
- `document.hidden` останавливает polling;
- settings polling (5 с) пропускает скрытую вкладку.

Положительный эффект:

- нет фонового трафика скрытой вкладки;
- SSE остаётся единственным live-каналом;
- fallback не дублирует события.

## 4. Document metadata cache

![Document cache](diagrams/document-cache.png)

```text
open page 1 → fetch metadata → cache
open page 2 → cache hit → page fetch only
```

Положительный эффект:

- метаданные запрашиваются один раз;
- page fetch остаётся с AbortController;
- меньше запросов при листании документа.

## 5. Общая карта Phase E

![Phase E overview](diagrams/phaseE-overview.png)

Итог:

- SearchRequestState;
- chip → search;
- hidden-aware SSE/polling;
- metadata cache;
- контрактные тесты.

## 6. Чем защищено

| Инвариант | Тест |
|---|---|
| fixed page size | `test_search_results_use_fixed_page_size` |
| requestId | `test_phase_e_single_search_request_state` |
| chip search | `test_phase_e_chip_removal_starts_new_search` |
| hidden polling | `test_phase_e_polling_is_hidden_aware` |
| metadata cache | `test_phase_e_document_metadata_cache` |
| SSE lastEventId/gap | `tests/js/sse_contract.test.mjs` |

## 7. Проверки

```text
unit/API .......................... 1205 passed
smoke/Playwright .................. 95 passed
Node SSE tests .................... 2 passed
ruff .............................. clean
mypy .............................. 253 files, strict
```

## 8. Ограничение

Диаграммы отражают код 1.1.88. Target `192.168.0.151`
недоступен; production-проверка Phase E не выполнена.
D-01/D-04 остаются незавершёнными.
