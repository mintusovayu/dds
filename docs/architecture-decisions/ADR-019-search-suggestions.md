# ADR-019: Серверные подсказки поиска

Дата: 2026-11-30
Статус: accepted

## Контекст

Этап 1 автодополнения работал только с локальными источниками:
историей, сохранёнными поисками и справочниками. Он не мог
подсказывать названия документов и имена файлов.

Для этапа 2 нужен серверный источник, но:

- поиск на каждое нажатие недопустим;
- роутер не должен содержать SQL;
- подсказки не должны отдавать фрагменты текста и полные пути;
- ответ должен укладываться в p95 ≤ 50 мс;
- текущая схема требует префиксных индексов по названию и имени файла.

## Альтернативы

1. **FTS5 `MATCH prefix*` на каждый keystroke.**
   Отклонено: FTS5 плохо подходит для коротких префиксов, возможны
   дорогие запросы и шумные термины.

2. **Полный скан `documents` с `LIKE '%prefix%'`.**
   Отклонено: 154 тыс. документов, нет индекса, высокая latency.

3. **Отдельный словарь терминов `suggestion_term`.**
   Отложено до этапа 3: требует миграции и заполнения при индексации.

4. **Префиксный read-side запрос по `doc_title` и basename файла.**
   Принято: соответствует read-side модели, не требует FTS-запросов.

## Решение

Добавить:

```text
GET /api/search/suggest
SearchSuggestionService            (application)
ISearchSuggestionRepository        (domain)
SqliteSearchSuggestionRepository   (infrastructure)
```

### Схема v21

Два префиксных индекса:

```sql
CREATE INDEX idx_documents_title_nocase
ON documents (doc_title COLLATE NOCASE);

CREATE INDEX idx_documents_basename_nocase
ON documents (
  substr(file_path,
         length(rtrim(file_path,
           replace(replace(file_path, '/', ''), '\', ''))) + 1)
  COLLATE NOCASE
);
```

Basename вычисляется SQLite-выражением без нового столбца: это
сохраняет запись документов и не требует перезаписи 154 тыс. строк.

### Сервис

`SearchSuggestionService`:

- принимает префикс ≥2 символов;
- фильтрует по object/discipline/document_type;
- объединяет title и basename;
- дедуплицирует по `doc_id`;
- ранжирует по точности префикса, длине и алфавиту;
- имеет per-worker LRU+TTL кэш (512 записей, 30 секунд).

### API

```text
GET /api/search/suggest?q=hyd&limit=8
```

Ответ содержит только:

```text
id, kind, text, label, hint, score
```

Без snippet, полного пути и текста страниц.

## Последствия

Плюсы:

- подсказки по названиям и именам файлов;
- нет FTS-сканов на keystroke;
- тонкий роутер, SQL изолирован;
- кэш снижает повторные запросы;
- UI этапа 1 получает асинхронный источник без смены разметки.

Минусы/риски:

- миграция v21 создаёт два индекса на большой БД;
- `NOCASE` SQLite не полностью учитывает регистр кириллицы;
- кэш инвалидируется по TTL, а не по событию сканирования;
- file basename индекс использует SQLite-выражение, чувствительное
  к смене формулы;
- `latest_only` и роли в подсказках пока не учитываются.

## Ссылки

- `reports/search-autocomplete-stage1-2026-11-30.md`
- `reports/concepts/search-autocomplete-concept-2026-11-30.md`
- `dds_core/infrastructure/database.py`
- `dds_core/application/search_suggestion_service.py`
