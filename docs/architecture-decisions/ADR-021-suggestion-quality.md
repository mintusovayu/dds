# ADR-021: Качество подсказок — популярность, профили, метрики

Дата: 2026-11-30
Статус: accepted

## Контекст

После этапов 1–3 автодополнение умеет:

- историю, сохранённые поиски, справочники;
- названия документов и имена файлов;
- словарь терминов.

Для этапа 4 нужны сигналы качества:

- популярные запросы;
- настраиваемые веса;
- контекстные термины;
- метрики эффективности и A/B-профили.

## Решение

### Схема v23/v24

v23 добавляет популярность и контекстные термины; v24 — staging-таблицы
для атомарной замены словаря.

```sql
CREATE TABLE query_popularity (
    query_key TEXT PRIMARY KEY,
    display_query TEXT NOT NULL,
    hits INTEGER NOT NULL DEFAULT 0,
    last_seen TEXT NOT NULL
);

CREATE TABLE suggestion_term_context (
    term TEXT NOT NULL,
    object_code TEXT NOT NULL DEFAULT '',
    discipline_code TEXT NOT NULL DEFAULT '',
    document_type_code TEXT NOT NULL DEFAULT '',
    frequency INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (term, object_code, discipline_code, document_type_code)
);
```

### Атомарное обновление (v24)

Словарь и контекст собираются в `suggestion_term_staging` /
`suggestion_term_context_staging`. Затем одной транзакцией старые
таблицы заменяются новыми. API не видит пустой или частичный словарь.

### Популярность

`SearchSuggestionService.record_query()` вызывается после успешного
поиска (`total > 0`, непустой query). Хранится только агрегат:

```text
query_key (casefold), display_query, hits, last_seen
```

Пользователь, сессия, IP и результаты не сохраняются.

### Контекстные термины

Вторичное сканирование перестраивает только контекстные термины
(по названиям/фильтрам), без полного чтения `page_text`.

`rebuild_terms()` дополнительно строит `suggestion_term_context` из
`doc_title` и basename документов. При выбранных фильтрах
`object_code` / `discipline_code` / `document_type_code` сервис
запрашивает контекстную таблицу; без фильтров — глобальный словарь.

Это контекст по названиям, а не по полному тексту страниц: полная
матрица term × document была бы слишком большой.

### Профили ранжирования

```text
balanced   — документы/термины/популярные 1.0 / 1.0 / 1.0
terms      — 0.85 / 1.3 / 0.75
popular    — 0.9 / 0.8 / 1.35
```

Профиль передаётся в `/api/search/suggest?profile=...` и участвует в
ключе кэша. Это база для A/B: клиент/эксперимент может выбрать
профиль без изменения кода сервиса.

### Метрики

`SearchSuggestionService.stats()`:

```text
requests, cache_hits, documents, terms, popular
```

Endpoint:

```text
GET /api/search/suggest/stats
```

## Последствия

Плюсы:

- популярные запросы усиливают релевантность;
- контекстные Term suggestions по фильтрам;
- A/B-профили без миграции клиента;
- базовые счётчики для качества.

Минусы/риски:

- популярность не различает пользователей и легко «залипает» на
  старых запросах;
- контекстные термины только по названиям, не по тексту страниц;
- метрики per-worker, не глобальные;
- нужна политика retention для query_popularity;
- профиль по умолчанию остаётся balanced.

## Ссылки

- `reports/search-autocomplete-stage4-2026-11-30.md`
- ADR-019, ADR-020
