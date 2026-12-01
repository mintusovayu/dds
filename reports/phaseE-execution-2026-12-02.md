# Phase E: Frontend state and traffic — выполнено

Дата: 2026-12-02
Версия: 1.1.88
Схема: 29

## 1. E-01 SearchRequestState

Добавлено в `dds_web/static/js/search.js`:

- `PAGE_SIZE = 24`;
- `SearchRequestState {query, filters, page, pageSize, requestId, sort}`;
- `SearchState.requestId`;
- fixed page size не зависит от viewport;
- удалён `fitResultsToViewport` и динамический `autoFetchLimit`;
- stale guard: `requestId` + identity `AbortController`;
- один in-flight запрос, новый отменяет предыдущий.

Тесты:

- `test_phase_e_single_search_request_state`;
- `test_search_results_use_fixed_page_size`;
- `test_filter_only_fetch_headroom_is_fixed`.

## 2. E-02 Chips / applied snapshot

- chips рендерятся из applied snapshot;
- снятие чипа:
  1. `FilterCoordinator.clearFilter`;
  2. `SearchModule.performSearch(query, 1)`;
  3. новый запрос.
- сброс фильтров уже перезапускает поиск.

Тест:

- `test_phase_e_chip_removal_starts_new_search`.

## 3. E-03 SSE / polling

- один `SSEModule` manager;
- `lastEventId` при ручном reconnect (Phase C);
- polling только fallback;
- hidden-tab guard в `scan_monitor.js`;
- настройки не опрашивают скрытую вкладку.

Тесты:

- `test_phase_e_polling_is_hidden_aware`;
- `tests/js/sse_contract.test.mjs`.

## 4. E-04 Document metadata cache

`document_loader.js`:

- `_metadataCache` по `docId`;
- повторные страницы не запрашивают `/api/documents/{id}`;
- page fetch остаётся с AbortController;
- tag card уже использует abort.

Тест:

- `test_phase_e_document_metadata_cache`.

## 5. E-05 Tests

Добавлено:

- Node SSE contract (2);
- static frontend contract tests;
- fixed page size tests;
- chip search contract.

Smoke 95 проходит.

## 6. Проверки

```text
unit/API .......................... 1205 passed
smoke/Playwright .................. 95 passed
Node SSE tests .................... 2 passed
ruff .............................. clean
mypy .............................. 253 files, strict
lint-imports ...................... 5/5 kept
bundle ............................ rebuilt
```

## 7. Release

```text
dist/dds-1.1.88.zip
SHA-256: d0539820626b15cf63adb18cac5bcd19bbc277537e164f5c53edf447e0d2e041
files: 244
verify: OK
```

## 8. Target

Target `192.168.0.151` недоступен. После включения проверить:

- фиксированный размер страницы 24;
- rapid search / stale response;
- снятие чипа → новый поиск;
- SSE reconnect после обрыва;
- скрытая вкладка не опрашивает статус;
- открытие нескольких страниц документа без повторного metadata fetch.

## 9. Готовность Phase F

Phase E локально завершена.
**К Phase F готов.**

Ограничение: Phase D (D-01/D-04) остаётся незавершённой;
production-проверки Phase E на target невозможны.
