# Phase D: Data and performance — частично завершена

Дата: 2026-12-02
Версия: 1.1.87
Схема: 29

## Статус по стадиям

| Стадия | Статус | Что сделано |
|---|---|---|
| D-01 doc-level FTS | 🟡 partially | candidate-cap до GROUP BY; doc-level FTS table не введена |
| D-02 tag filter | 🟢 | `tag_evidence` prefix + индекс вместо `page_text LIKE` |
| D-03 tag rebuild | 🟢 | `iter_rows(batch_size=1000)` |
| D-04 normalized duplication | 🔴 deferred | требует contentless FTS + пересборки 2.3M страниц |
| D-05 startup check | 🟢 | presence-probes вместо полных COUNT |
| D-06 deletion cleanup | 🟢 | tag_evidence/tag_relation/tag_doc_state |
| D-07 tests/plans | 🟢 | query-plan + phase D тесты |

## D-01. FTS candidate cap

В `FTS5SearchBackend` page-query теперь ограничивает candidate rows
до `GROUP BY`:

```text
candidate_limit = min(200_000, max(5000, (offset+limit)*50))
```

Это предотвращает материализацию всех совпавших страниц на широком
запросе. Полный `COUNT(DISTINCT)` остаётся точным.

Ограничение: это **не** отдельная doc-level FTS-таблица; при глубокой
пагинации/очень широком запросе candidate cap может влиять на
полноту. Полноценный doc-level FTS требует schema migration и
backfill.

## D-02. Tag filter

`MetadataFilterQueryBuilder` для `tags_only`:

```sql
EXISTS (
  SELECT 1 FROM tag_evidence te
  WHERE te.doc_id = d.doc_id AND te.tag LIKE ? ESCAPE '\'
)
```

- prefix-семантика (`"TAG%"`);
- индекс `idx_tag_evidence_tag_doc (tag, doc_id)`;
- убран `LIKE` по `page_text.text_content`.

Тест `test_tags_only_uses_tag_evidence_prefix_condition`.

## D-03. Streaming tag rebuild

`_extract_all_tags` читает `page_text` через `iter_rows` с batch=1000
вместо `fetchall`.

Ограничение: `evidence`/`relations` пока накапливаются в памяти;
полный streaming-write в БД — следующий шаг.

## D-04. Normalized duplication

Не выполнено. Причина:

- `text_index_fts` — external-content FTS, `normalized_text` нужна
  для индекса/сниппетов;
- удаление колонки требует contentless FTS (`contentless_delete=1`),
  пересборки 2.3M страниц, изменения delete/update и проверки на
  копии БД;
- это destructive migration, не совместимая с «безопасным subset».

Решение зафиксировано в ADR-030 как отдельный проект.

## D-05. Startup index check

`DatabaseManager.index_status()` больше не делает:

- `COUNT(DISTINCT doc_id)` по FTS;
- `COUNT(*)` по page_text.

Вместо этого — `SELECT 1 ... LIMIT 1` presence probes.
`COUNT(*) FROM documents` остаётся (154k строк, дешёвый).

## D-06. Deletion cleanup

`remove_document` теперь удаляет:

- `tag_evidence`;
- `tag_relation`;
- `tag_doc_state`.

Тест `test_remove_document_cleans_tag_tables`.

## D-07. Tests

Добавлено:

- `tests/test_phaseD_data_performance.py`;
- `test_query_plans.py::test_tags_only_filter_uses_tag_evidence_index`;
- `test_remove_document_cleans_tag_tables`.

## Проверки

```text
unit/API .......................... 1188 passed
smoke/Playwright .................. 95 passed
ruff .............................. clean
mypy .............................. 251 files, strict
lint-imports ...................... 5/5 kept
docs consistency .................. 0 errors
```

## Release

```text
dist/dds-1.1.87.zip
SHA-256: 43e710891f3d93afa3f41cf330a9c9a6611e769028f3d1bffa26b2e450ea9644
files: 244
verify: OK
```

## Вывод

Phase D **не завершена полностью**:

- D-02/D-03/D-05/D-06 закрыты;
- D-01 закрыт частично (candidate cap, не doc-level FTS);
- D-04 отложен как destructive migration.

**К Phase E переходить рано.** До E нужно решить D-01
(doc-level FTS/keyset) и D-04 (contentless FTS) на копии БД,
снять backup и прогнать production-бенчмарки.
