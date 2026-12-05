# DDS: автодополнение поиска — этап 3

> Исторический отчёт. На этапе 4 словарь переведён с page_text на
> агрегат контекста (doc_title/basename); актуальные цифры — в
> `search-autocomplete-stage4-2026-11-30.md`.

Дата: 2026-11-30
Статус: **этап 3 завершён**, готов к этапу 4
Версия: 1.1.55
ADR: [ADR-020](../docs/architecture-decisions/ADR-020-suggestion-terms.md)

## 1. Что добавлено

Материализованный словарь терминов:

- таблица `suggestion_term`;
- частота по страницам;
- стоп-лист;
- фильтрация смешанных Latin/Cyrillic OCR-токенов;
- группа «Термины» в автодополнении;
- перестроение после сканирования;
- инвалидация серверного кэша.

## 2. Все операции — на копии БД

Рабочая БД не изменялась.

```text
Оригинал: stage2_db.db        schema 20, 154 060 документов
Копия:    stage3_db_copy.db   schema 22, 154 060 документов
```

Копия создана через:

```bash
sqlite3 stage2_db.db ".backup 'stage3_db_copy.db'"
```

Проверка копии:

```text
PRAGMA integrity_check = ok
schema_version         = 22
documents              = 154 060
suggestion_term        = 773 942
```

## 3. Схема v22

```sql
CREATE TABLE suggestion_term (
    term TEXT PRIMARY KEY,
    display_text TEXT NOT NULL,
    frequency INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);
CREATE INDEX idx_suggestion_term_prefix
ON suggestion_term (term COLLATE NOCASE);
```

## 4. Заполнение словаря

Основной путь:

```sql
fts5vocab('text_index_fts', 'row')
```

Fallback для сборок SQLite без `fts5vocab`:

- потоковое чтение `page_text.normalized_text`;
- Unicode-токенизация;
- частота = число страниц с термином;
- длина 3…40;
- без числовых токенов;
- стоп-лист;
- отбрасывание слов со смешанной кириллицей и латиницей.

В текущем Python/SQLite `fts5vocab` недоступен, поэтому словарь
построен fallback-токенизатором. Инструмент:

```bash
PYTHONPATH=. .venv/bin/python tools/rebuild_suggestion_terms.py \
  --db stage3_db_copy.db
```

Результат:

```text
schema=22 suggestion_terms=773942
```

## 5. API

`/api/search/suggest` теперь возвращает:

```text
kind=document  → название/имя файла
kind=term      → термин словаря
```

Пример фактического ответа на копии:

```text
hyd      → hyd, hydac, hydro, hydraulic, hydrostatic
pesch    → peschanka, peschenka, …
copper   → copper, copperproject, …
```

Сервис резервирует место под термин, чтобы документы не вытесняли
группу «Термины» полностью.

## 6. Клиент

- локальные группы этапа 1;
- `Документы` этапа 2;
- новая группа `Термины`;
- тот же debounce 180 мс, AbortController и кэш;
- выбор термина подставляет текст в строку поиска.

![Термины в автодополнении](reports/concepts/search-panel/autocomplete-stage3.png)

## 7. Перестроение и кэш

`ScanOrchestrator` после успешного сканирования с `indexed_files > 0`
запускает `rebuild_terms()` в фоновом executor.

После перестроения:

```text
SearchSuggestionService.invalidate()
```

TTL-кэш также остаётся страховкой.

## 8. Производительность на копии

Фактические замеры API на копии (30 запросов, 4 префикса):

```text
p50: 5.8 мс
p95: 8.8 мс
max: 11.3 мс
```

Это укладывается в бюджет p95 ≤ 50 мс.

Словарь:

```text
773 942 термина
```

## 9. Проверки

```text
unit/API .......................... 1124 passed
smoke/Playwright .................. 94 passed
ruff .............................. passed
mypy .............................. 221 files, strict
lint-imports ...................... 5/5 kept
docs consistency .................. OK
```

Добавлены тесты:

- построение словаря;
- частота и стоп-лист;
- fallback-токенизатор;
- поиск терминов по префиксу;
- kind=term в API;
- группа «Термины» в клиенте;
- миграция v22;
- резервирование места под термин.

## 10. Ограничения

- термины пока не фильтруются по object/discipline/type;
- OCR-шум остаётся, хотя стоп-лист и mixed-script фильтр его снижают;
- fallback-построение читает весь `page_text` и занимает время;
- словарь занимает ~место в БД;
- кэш per-worker: при multi-worker инвалидация не общая;
- рабочая БД ещё не мигрирована на v21/v22.

## 11. Готовность к этапу 4

Этап 4:

```text
популярные запросы
настройка весов
синонимы/алиасы
контекстные термины по фильтрам
A/B и acceptance rate
production-метрики
```

Предусловия:

1. ADR-021 для телеметрии/ранжирования.
2. Production backup + миграция v21/v22.
3. Замер p95 на рабочей БД.
4. Механизм общей инвалидации кэша для multi-worker.
5. Политика хранения пользовательских запросов.

UI, API и словарь этапа 3 готовы к добавлению новых сигналов
ранжирования без смены клиентского контракта.

## 12. Release

```text
dist/dds-1.1.55.zip
SHA-256: 3bb22db90ac446133243e3f7ffca3bc030cff9d350207b19deda06eea6f36726
files: 224
verify: OK
```

### Внешние ограничения

- SMB-target `\\192.168.0.151\Share\DDS_CUTOVER` недоступен
  (`NT_STATUS_CONNECTION_REFUSED`);
- оригинальная БД и процесс 8012 не изменялись;
- копия работает на `http://127.0.0.1:8013` (1.1.55, schema 22);
- миграция рабочей БД не выполнялась;
- перед production-запуском обязателен backup.

## 13. Решение

**Этап 3 завершён на копии рабочей БД. Готовность к этапу 4 —
подтверждаю.**

Переход к этапу 4 — после production-миграции и принятия ADR-021.
