# DDS: восстановление подсветки поисковых запросов

Дата: 2026-12-14  
Версия: 1.4.43

## Симптом

В UI поисковые сниппеты отображались без выделения совпадений.

## Проверка

Сервер на тестовой БД формировал корректные маркеры:

```text
[[DDS_HIGHLIGHT_START]]бетон[[DDS_HIGHLIGHT_END]]
[[DDS_HIGHLIGHT_START]]backup[[DDS_HIGHLIGHT_END]]
```

и отдавал `terms`:

```text
('бетон',)
('backup',)
('1161-FSC-1021',)
```

Значит, серверная часть не была основной причиной. Клиент умел
превращать только маркеры в `<b>`, но не имел fallback для ответа,
где `terms` есть, а маркер отсутствует/потерян.

## Исправление

1. `build_snippet` при неподходящих plan-терминах откатывается к
   `query_terms(query)`, а не теряет сниппет.
2. `escapeAndHighlight(text, terms)`:
   - сначала использует серверные маркеры;
   - если маркеров нет, безопасно подсвечивает `terms`;
   - HTML-экранирование сохраняется.
3. Main result и раскрытые страницы передают `page.terms`.
4. `dds-core.bundle.js` пересобран.

## Проверки

```text
pytest: 1908 passed
quality gates: PASS
aspects: 34/34
behavior: 34/34
lint-imports: 5/5
```

## Release

```text
1.4.43
release:
250240961f18b516563c72c254a126953fe618755047645a2da58d24cd2466ac
target bundle:
4dd666eb2c399664c9f8a33a678c433c56248d64426b4027482fed97d6dcbafc
```


## Regression tests

- `tests/test_snippet_builder.py` — серверные terms/маркеры и fallback.
- `tests/smoke/test_smoke_playwright.py::test_search_snippet_highlights_query` —
  реальный браузерный поиск, проверка `<b>` в `.search-snippet-cell .snippet`.
- `tests/test_query_search_plan.py` — plan terms доходят до результата.
