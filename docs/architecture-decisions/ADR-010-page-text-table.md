# ADR-010: Page Text Table

| Поле | Значение |
|---|---|
| Дата | 2026-11-17 |
| Автор | mintusovayu |
| Статус | accepted |
| Supersedes | — |
| Superseded-by | — |
| Связанные ADR | ADR-005 (DocumentIndexPlan), ADR-008 (Read-side SQL cleanup) |
| Фаза внедрения | 10 |

---

## Контекст

Предпросмотр документа и пакетная загрузка текста страниц читают
`text_content` запросом:

```sql
SELECT text_content FROM text_index_fts
WHERE doc_id = ? AND page_number = ?
```

`text_index_fts` — виртуальная таблица FTS5. Условие по `doc_id` и
`page_number` без `MATCH` не использует FTS-индекс и приводит к
**полному сканированию** виртуальной таблицы. По логу
`db.query_slow` такие запросы занимают **2.5–3 секунды** при
128 402 строках; пакетная загрузка 20 страниц рискует упереться в
таймаут 30 с.

Требуется чтение текста страницы за время, не зависящее от объёма
всего индекса, без изменения семантики поиска (FTS5 остаётся
источником истины для `MATCH`/`snippet`/`bm25`).

---

## Альтернативы

### Альтернатива 1: оставить как есть

**Плюсы.**
- Ноль изменений схемы и кода.

**Минусы.**
- Латентность растёт линейно с числом страниц; предпросмотр и
  batch-эндпоинт деградируют.
- Таймауты и плохой UX.

**Итог.** Отклонена.

### Альтернатива 2: FTS5 external content + rowid

**Описание.** Использовать `documents`/отдельную таблицу как
external content для FTS5 и читать по `rowid`.

**Плюсы.**
- Один экземпляр текста (нет дублирования).

**Минусы.**
- Требует пересоздания FTS с `content=` и синхронизации rowid;
  сложная миграция и риск рассинхронизации.
- `rowid` FTS не совпадает с `(doc_id, page_number)` без
  дополнительного mapping.

**Итог.** Отклонена как несоразмерно рискованная.

### Альтернатива 3: отдельная таблица `page_text`

**Описание.** Регулярная таблица `page_text(doc_id, page_number,
text_content)` с PK `(doc_id, page_number)`; запись дублируется
рядом с FTS.

**Плюсы.**
- Чтение по PK — O(log n), миллисекунды.
- Простая схема и миграция; FTS не меняется.
- Прозрачно для `IDocumentRepository`.

**Минусы.**
- Дублирование текста (рост БД).
- Двойная запись и удаление в `SqliteIndexWriter`.

**Итог.** Принята.

---

## Решение

1. Миграция **v8** создаёт:

```sql
CREATE TABLE page_text (
    doc_id TEXT NOT NULL,
    page_number INTEGER NOT NULL,
    text_content TEXT NOT NULL,
    PRIMARY KEY (doc_id, page_number),
    FOREIGN KEY (doc_id) REFERENCES documents(doc_id) ON DELETE CASCADE
);
```

2. Миграция заполняет таблицу из `text_index_fts`
   (`INSERT ... SELECT doc_id, page_number, text_content`).
3. `SqliteIndexWriter` пишет страницы в `page_text` и
   `text_index_fts` в одной транзакции; при переиндексации и
   удалении документа чистит обе таблицы.
4. `SqliteDocumentRepository.get_page_text` читает из `page_text`.
5. Поиск (`MATCH`, `bm25`, `snippet`) продолжает работать по
   `text_index_fts` без изменений.

Инварианты:

- для каждой строки `text_index_fts` есть строка `page_text` с тем
  же `(doc_id, page_number)` и текстом;
- удаление документа удаляет обе записи;
- API/UI не меняются (контракт `get_page_text` прежний).

---

## Последствия

### Положительные

- `get_page_text` — миллисекунды вместо секунд.
- Batch-загрузка страниц перестаёт упираться в таймаут.
- Схема остаётся простой, FTS-специфика не протекает в application.

### Отрицательные

- БД растёт на объём текстового слоя (дублирование).
- Двойная запись увеличивает стоимость индексации (незначительно
  на фоне извлечения PDF).
- Миграция v8 переписывает 128k строк — разово, под транзакцией.

### Известные ограничения

- `text_index_fts` и `page_text` должны изменяться только через
  `SqliteIndexWriter`; прямые ручные правки могут рассинхронизировать
  таблицы.
- Полнотекстовый поиск по-прежнему идёт через FTS5; `page_text` —
  только read-model для предпросмотра.

---

## Ссылки

- Реализация: `dds_core/infrastructure/database.py`,
  `dds_core/infrastructure/sqlite_index_writer.py`,
  `dds_core/infrastructure/sqlite_document_repository.py`.
- Тесты: `tests/test_sqlite_document_repository.py`,
  `tests/test_sqlite_index_writer.py`,
  `tests/test_page_text_migration.py`.
- Связанные решения: ADR-005, ADR-008.
