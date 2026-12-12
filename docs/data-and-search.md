# Данные и поиск

## SQLite

Одна БД SQLite, WAL, один writer. Схема версионируется
`CURRENT_SCHEMA_VERSION` (v38). Миграции — только через
`DatabaseManager`; ручные `ALTER` запрещены.

Ключевые таблицы:

| Таблица | Назначение |
|---|---|
| `documents` | документ, путь, hash, размер, страницы, метаданные |
| `page_text` | read-model текста страниц |
| `text_index_fts` | contentless page-level FTS5 |
| `document_search_fts` | doc-level FTS5 (title/path/pages) |
| `scan_state` | состояние/владелец/heartbeat сканирования |
| `scan_errors` | ошибки файлов |
| `scan_metrics` | stage-метрики |
| `document_families/members/relations` | семейства и связи |
| `tag_*` | теги, evidence, trigram FTS |
| `suggestion_term*` | словарь подсказок |
| `document_dwg_pdf_links` | связь DWG → PDF |
| `document_native_files` | view/edit native-файлов |

Индексы: `UNIQUE(file_hash)` достаточно; redundant
`idx_documents_file_hash` удалён (v38). Пути/дата/названия имеют
отдельные индексы. Горячие запросы проверяются `tests/test_query_plans.py`.

`PRAGMA`:

- `cache_size` — 16 MiB (4096 pages);
- `mmap_size` — 64 MiB;
- WAL checkpoint `TRUNCATE` при закрытии адаптера;
- `busy_timeout` — из config.

## Поиск

```text
query → normalize_search_query → document_search_fts (doc-level)
→ filters/joins → rank/page → q2 page_text для сниппетов
```

- FTS5 `unicode61`, BM25.
- `document_search_fts` содержит title/path/normalized text.
- Сниппеты и термины подсветки строит сервер; клиент не парсит FTS-маркеры.
- Фильтры: object/discipline/type/tags/role, module views.
- Module filters дедуплицируют doc_id; totals не завышаются.
- `unmatched_only` игнорирует остальные фильтры.
- Пустой запрос → документы без FTS; `DISTINCT`.
- Кэш поиска инвалидируется после сканирования/изменений.

## Индексация

`DocumentIndexPlan` → `SqliteIndexWriter`:

1. удалить page FTS/text/doc FTS/tag evidence текущего doc;
2. upsert `documents` (сохраняет `doc_title`);
3. вставить page_text + page FTS;
4. вставить doc FTS с title/path/body;
5. batch через SAVEPOINT.

RB_DocCard importer обновляет `doc_title` и refresh doc FTS.
Переиндексация не теряет title.

## Идентификаторы и связи

- identifier index — отдельный слой для поиска по кодам;
- document families: official/AS/FD/TQR;
- relations: auto/manual, review_status, unresolved; rebuild не должен
  терять manual/confirmed;
- relation batch пишет chunks по 500 statements, чтобы не держать
  весь корпус в памяти.

## TQR / RB_DocCard / reference data

- RB_DocCard XLSX: WBS, discipline, DocTitle, ObjectCode; preview/apply.
- TQR registry XLSX: загружается admin; связи TQR обновляются.
- reference data: `docs/default_references.json` — коды/алиасы для
  фильтров; `docs/equipment-type-dictionary.json` — типы оборудования.
- Импорт XLSX не выполняет PDF-индексацию.

## Диагностика

```sql
SELECT name FROM sqlite_master WHERE type='table';
SELECT * FROM schema_version ORDER BY 1 DESC LIMIT 3;
SELECT COUNT(*) FROM documents;
SELECT COUNT(*) FROM page_text;
```

Только `sqlite3 -readonly` для боевой БД. `VACUUM/REINDEX` — только
по явному решению и с backup.
