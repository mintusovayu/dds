# Known-inactive DWG text subsystem

**Status:** intentionally inactive, **not dead code**.
**Default:** `DDS_DWG_TEXT_INDEXING=0`.
**Decision:** deferred — ask before every dead-code cleanup.

This page is the **question register** for dead-code audits, not a standing
delete order and not a permanent protection order. At the start of every
cleanup, list these elements and ask the user whether to delete, keep or
partially remove them. Do not act until the user answers for that cleanup.

## Why it is inactive

DWG text extraction produced ~37 million rows on the target and grew the
database from less than 15 GB to 32 GiB, while adding little practical value.
The write path is now opt-in; the schema and code remain for compatibility
and possible later re-enablement.

Re-enable only by explicit decision and with a fresh performance review:

```text
DDS_DWG_TEXT_INDEXING=1
```

The default must remain `0` for normal installations.

## Inactive write/indexing path

These are retained, but not called in the default configuration:

```text
dds_core/application/dwg_text_indexing_service.py
dds_core/application/dwg_text_index_service.py
dds_core/application/dwg_text_correlation_service.py
dds_core/infrastructure/sqlite_dwg_text_repository.py   (write methods)
dds_web/bootstrap/dwg.py                                (text-indexing composition)
dds_web/routers/dwg.py                                  (POST .../dwg/index-text)
tools/dwg_text_index.py
tools/dwg_text_correlate.py
tests/test_dwg_text_indexing_service.py
tests/test_dwg_text_index_service.py
tests/dwg/test_text_index_job.py
```

The **read/search merge** remains wired but returns nothing while the
tables are empty:

```text
dds_core/application/dwg_text_search_service.py
dds_core/application/search_engine.py                   (DWG text merge)
dds_core/domain/dwg_text.py
dds_core/domain/interfaces.py                           (DWG text protocols)
dds_web/bootstrap/components.py                         (read-side composition)
tests/test_dwg_text_search.py
tests/test_dwg_text_correlation.py
```

`tools/dwg_corpus_report.py` and the DWG corpus tooling are diagnostic
utilities, not part of the normal scan path. Keep them with the corpus
tooling.

## Database tables kept in schema

The following tables are created by migrations and remain present:

```text
dwg_text_documents
dwg_text_units
dwg_text_fts
dwg_text_fts_config
dwg_text_fts_content
dwg_text_fts_data
dwg_text_fts_docsize
dwg_text_fts_idx
```

Triggers:

```text
dwg_text_units_delete_fts
documents_delete_dwg_text_fts
```

After `tools/purge_dwg_text.py`:

- `dwg_text_documents`, `dwg_text_units` and `dwg_text_fts` have zero rows;
- all tables above still exist; schema version and definitions are unchanged;
- no normal scan, startup or secondary scan writes to them;
- DWG text search returns no results.

Dropping these tables changes the schema. It is a separate decision from
deleting code and requires an explicit migration plan. Do not drop them
silently as part of a code cleanup.

## Audit instruction

When reviewing dead code:

1. Check this page first.
2. Include the register in the cleanup report, grouped as:
   - inactive write/indexing path;
   - read/search wiring;
   - `dwg_text_*` tables and triggers;
   - tools and tests.
3. **Ask the user explicitly** whether to delete, keep or partially remove
   them. Use a direct question; do not hide it in a general "cleanup?"
   prompt.
4. Until the answer, **keep** them. A previous "keep" is not a decision for
   the current cleanup; ask again.
5. If the answer is "delete", plan code removal and, separately, the schema
   migration for the tables.
6. If the answer is "keep", record it and leave the elements untouched.
7. `tools/purge_dwg_text.py` itself is an **active operational tool** and
   must not be removed.

Example question:

```text
Зафиксирован неактивный DWG-текстовый контур:
- код извлечения/индексации;
- read/search-обвязка;
- таблицы dwg_text_*.
Удалить его сейчас, оставить или удалить частично?
```


## Decision log

Append one row when the user answers during a cleanup. Do not infer a
decision from silence or from a previous cleanup.

| Date | Cleanup scope | User decision | Action |
|---|---|---|---|
| 2026-12-07 | register created | pending | keep until the next cleanup asks |
