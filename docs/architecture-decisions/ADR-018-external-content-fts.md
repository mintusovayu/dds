# ADR-018: External-content FTS5 и одна копия normal/original текста

Дата: 2026-11-24
Статус: accepted

## Контекст

`page_text` хранил оригинальный текст страницы, а `text_index_fts`
содержал одновременно `text_content` и `normalized_text`. Оба
поля индексировались FTS5. В результате:

- исходный текст хранился дважды;
- FTS-индекс строился по двум текстовым колонкам;
- БД занимала 28 ГБ и плохо помещалась в page cache;
- холодные запросы и backup были медленными.

Нормализованный текст нужен для нечувствительного к раскладке поиска,
исходный — для сниппетов и подсветки. Оба нужны, но по одной копии.

## Решение

Использовать external-content FTS5:

```sql
CREATE TABLE page_text (
    doc_id TEXT NOT NULL,
    page_number INTEGER NOT NULL,
    text_content TEXT NOT NULL,
    normalized_text TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (doc_id, page_number)
);

CREATE VIRTUAL TABLE text_index_fts USING fts5(
    doc_id UNINDEXED,
    page_number UNINDEXED,
    text_content UNINDEXED,
    normalized_text,
    content='page_text',
    content_rowid='rowid',
    tokenize='unicode61',
    detail=full
);
```

FTS индексирует только `normalized_text`; `text_content` остаётся
в content-таблице для сниппетов. Синхронизация — через триггеры
`page_text_ai/ad/au`.

Writer пишет только `page_text`; прямые INSERT/DELETE в FTS и
`text_index_page_map` удалены.

## Последствия

Плюсы:

- одна копия original и одна копия normalized;
- FTS-индекс без дублирующей колонки;
- размер staging-БД уменьшился с 28 до 16.7 ГБ (44.2%);
- warm-поиск p50 91→75 мс, p95 1170→1035 мс;
- backup и page cache работают с меньшим файлом.

Минусы/риски:

- требуется миграция и переиндексация;
- `detail=full` обязателен для фраз/подсветки;
- writer больше не управляет FTS напрямую;
- старые тесты/инструменты, использующие `text_index_page_map`,
  должны быть обновлены;
- BM25-ранжирование меняется, потому что исчезает индекс по
  original; gate: top-1 ≥90%, top-10 overlap ≥85%, total diff=0.

## Ссылки

- `reports/stage2-baseline-2026-11-24.md`
- `docs/architecture-modernization-plan.md`
- ADR-010 (page_text)
