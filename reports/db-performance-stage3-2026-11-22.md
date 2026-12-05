# Этап 3: производительность БД (FTS rowid mapping)

Дата: 2026-11-22
Связанный план: `reports/logging-remediation-plan-2026-11-22.md`

## 1. Проблема из лога

Самая тяжёлая SQL-операция:

```sql
SELECT rowid, doc_id
FROM text_index_fts
WHERE doc_id IN (?, ?, ...)
```

```text
Событий: 211
p50:     12.2 с
max:     599.6 с
```

`doc_id` в FTS5 — обычная (UNINDEXED) колонка. Поиск по ней
сканирует всю виртуальную таблицу. На целевом объёме это
блокировало batch-запись и приводило к таймаутам.

## 2. Решение

Добавлена обычная таблица:

```sql
CREATE TABLE text_index_page_map (
    rowid INTEGER PRIMARY KEY,
    doc_id TEXT NOT NULL,
    page_number INTEGER NOT NULL,
    UNIQUE(doc_id, page_number)
);

CREATE INDEX idx_text_index_page_map_doc
ON text_index_page_map(doc_id);
```

Она хранит соответствие FTS-rowid ↔ doc_id/page_number.

### Запись

На каждую вставленную FTS-страницу сразу пишется mapping:

```sql
INSERT OR REPLACE INTO text_index_page_map
(rowid, doc_id, page_number)
VALUES (last_insert_rowid(), ?, ?);
```

`last_insert_rowid()` надёжно возвращает rowid FTS5-страницы
(проверено тестом).

### Удаление/перезапись

Перед перезаписью документа удаляется старый mapping, затем
удаляются FTS-строки по rowid из mapping.

`_existing_fts_rowids` теперь читает:

```sql
SELECT rowid, doc_id
FROM text_index_page_map
WHERE doc_id IN (...)
```

Это обычный индекс, а не скан FTS.

## 3. Миграция

`CURRENT_SCHEMA_VERSION` увеличен:

```text
15 → 16
```

Миграция v16:

1. создаёт `text_index_page_map`;
2. создаёт индекс по `doc_id`;
3. заполняет mapping из существующего `text_index_fts`:
   ```sql
   INSERT OR REPLACE INTO text_index_page_map
   (rowid, doc_id, page_number)
   SELECT rowid, doc_id, page_number
   FROM text_index_fts
   ```

Для старых тестовых БД без FTS-таблицы миграция сначала вызывает
`ensure_fts_schema()`.

## 4. Важно: миграция ещё не применена к рабочей БД

Код готов, тесты проходят на временных БД. **Рабочая БД schema v15
не мигрирована автоматически**, потому что это требует:

1. backup БД;
2. остановки сканирования;
3. отдельного окна обслуживания;
4. проверки времени backfill на целевом объёме.

Текущий запущенный процесс приложения остаётся на старой схеме.
При следующем перезапуске с новым кодом миграция выполнится
автоматически; перед этим обязателен backup.

## 5. Тесты

Добавлены/обновлены:

- `test_page_map_tracks_fts_rowids_and_cleans_up`;
- `test_migration_v16_backfills_text_index_page_map`;
- `test_plan_to_queries_structure` — новый порядок 5 + 3N;
- `test_existing_docs_use_fts_lookup` — mapping вместо FTS;
- миграционные тесты обновлены до v16.

Результат:

```text
pytest tests --ignore=tests/benchmarks .... 980 passed
smoke ..................................... 38 passed
unit/API .................................. 942 passed
ruff ...................................... passed
mypy ...................................... 192 files, strict
import-linter ............................. 5/5 kept
docs ...................................... 0 errors
```

## 6. Что осталось в этапе 3

- benchmark на копии целевой БД после миграции;
- индексы/переписывание запросов семейств;
- инкрементальный `index.refresh`;
- оптимизация identifier-поиска;
- проверка `EXPLAIN QUERY PLAN` на mapping-запросе.

## 7. Следующий шаг

После backup и миграции v16 — замерить:

```text
p95/max SELECT rowid, doc_id FROM text_index_page_map ...
```

Ожидаемо: миллисекунды вместо секунд/минут. Затем переходить
к семействам и `index.refresh`.
