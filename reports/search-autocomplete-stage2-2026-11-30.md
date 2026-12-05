# DDS: автодополнение поиска — этап 2

Дата: 2026-11-30
Статус: **этап 2 завершён**, готов к этапу 3
Версия: 1.1.54
ADR: [ADR-019](../docs/architecture-decisions/ADR-019-search-suggestions.md)

## 1. Что добавлено

Серверные подсказки по:

- `documents.doc_title`;
- имени файла (basename `documents.file_path`).

Локальные источники этапа 1 сохранены:

- история запросов;
- сохранённые поиски;
- объекты/дисциплины/типы документа.

## 2. Архитектура

```text
SearchAutocompleteController (JS)
        │ debounce 180 мс, AbortController
        ▼
GET /api/search/suggest
        ▼
SearchSuggestionService           (application)
        ▼
ISearchSuggestionRepository       (domain)
        ▼
SqliteSearchSuggestionRepository  (infrastructure)
```

- SQL отсутствует в роутере;
- домен не зависит от SQLite;
- сервис кэширует результаты per-worker;
- endpoint не отдаёт snippet, полный путь или текст страниц.

## 3. API

```http
GET /api/search/suggest?q=hyd&limit=8
    &object_code=2840
    &discipline_code=270
    &document_type_code=BKD
```

Ответ:

```json
{
  "query": "hyd",
  "items": [
    {
      "id": "doc:...",
      "kind": "document",
      "text": "Hydraulic calculation report",
      "label": "Hydraulic calculation report",
      "hint": "1800-HYDRAULIC-001.pdf",
      "score": 0.95
    }
  ]
}
```

Ограничения:

- `q` до 100 символов;
- минимум 2 символа для серверного запроса;
- `limit` 1…20.

## 4. Схема v21

```text
idx_documents_title_nocase
idx_documents_basename_nocase
```

Basename-индекс — выражение SQLite:

```sql
substr(file_path,
       length(rtrim(file_path,
         replace(replace(file_path, '/', ''), '\', ''))) + 1)
```

Это позволило не добавлять новый столбец и не перезаписывать 154 тыс.
строк.

`CURRENT_SCHEMA_VERSION = 21`.

## 5. Сервис

`SearchSuggestionService`:

- LRU+TTL: 512 записей, 30 секунд;
- ранжирование: точный префикс, начало, длина, алфавит;
- дедупликация по `doc_id`;
- объединение title и basename;
- фильтры object/discipline/document_type;
- `invalidate()` для сброса кэша.

## 6. Клиент

Добавлен асинхронный источник:

- debounce 180 мс;
- `AbortController` для отмены устаревшего запроса;
- клиентский кэш на 20 ключей;
- группа «Документы» после локальных групп;
- ответы для старого query игнорируются;
- при ошибке/404 подсказки просто не появляются, поиск не блокируется;
- серверный запрос не выполняется для пустого query и одного символа.

Локальные подсказки остаются мгновенными.

## 7. Производительность

Микробенчмарк на временной БД, 30 000 документов, 20 запросов:

```text
p50: 1.49 мс
max: 3.28 мс
план: SEARCH documents USING INDEX idx_documents_title_nocase
```

Бюджет p95 ≤ 50 мс на рабочей БД остаётся целью после миграции v21 и
прогрева page cache; на 154 тыс. документов ожидается в пределах
бюджета, но production-замер ещё не выполнен.

## 8. Проверки

```text
unit/API .......................... 1120 passed
smoke/Playwright .................. 94 passed
ruff .............................. passed
mypy .............................. 219 files, strict
lint-imports ...................... 5/5 kept
docs consistency .................. OK
```

Добавлены тесты:

- сервис: ранжирование, дедупликация, кэш, минимум 2 символа;
- SQLite-репозиторий: title + basename + object filter;
- наличие индексов v21 и миграция v20 → v21;
- API `/api/search/suggest`: контракт, 422 на limit;
- клиент: debounce, отсутствие запроса на 1 символ, группа
  «Документы», подстановка текста.

## 9. Ограничения

- `latest_only` и роли FD/AS/TQR в серверных подсказках пока не
  учитываются;
- SQLite `NOCASE` не полностью учитывает регистр кириллицы;
- TTL-кэш не инвалидируется по событию завершения сканирования;
- production-замер latency не выполнен, так как миграция v21 ещё не
  применена к рабочей БД;
- словарь терминов FTS5 не добавлен — это этап 3.

## 10. Готовность к этапу 3

Этап 3:

```text
suggestion_term
частота терминов
стоп-лист
заполнение при индексации
контекст фильтров
```

Предусловия:

1. ADR на материализованный словарь терминов.
2. Миграция v22.
3. Hook после завершения индексации/сканирования.
4. Инвалидация серверного кэша по ScanCompleted.
5. Production-замер подсказок после v21.

UI и API этапа 2 уже позволяют добавить новый источник без смены
контракта клиента.

## 11. Release

```text
dist/dds-1.1.54.zip
SHA-256: d12bccefbfbb60b42c4807cb292bf05d2e516092c2b3014a9b22ffe4d33885bb
files: 223
verify: OK
```

### Внешние ограничения

- SMB-target `\\192.168.0.151\Share\DDS_CUTOVER` недоступен
  (`NT_STATUS_CONNECTION_REFUSED`);
- локальный процесс 8012 удерживает старый instance lock и работает
  на schema v20 / version label 1.1.52;
- миграция v21 на рабочей БД не применялась;
- перед первым запуском 1.1.54 на рабочей БД обязателен backup.

Код, ADR и тесты этапа 2 завершены. Активация на рабочем экземпляре
требует освобождения lock, backup и рестарта.

## 12. Решение

**Этап 2 завершён. Готовность к этапу 3 — подтверждаю.**

Переход к этапу 3 — после применения v21, production-замера latency
и принятия ADR-020 для словаря терминов.
