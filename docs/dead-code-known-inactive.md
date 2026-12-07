# Known-inactive DWG text subsystem

**Status:** intentionally inactive, **not dead code**.
**Default:** `DDS_DWG_TEXT_INDEXING=0`.
**Decision:** keep for a possible future return of DWG effective-text search.

This page is the exception list for dead-code audits. If a static analysis
tool reports these files, endpoints or tables as unused, do **not** delete
them automatically. They are the reserved DWG text pipeline and its schema.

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

Do **not** drop these tables as part of a dead-code cleanup. A separate
migration would be required to remove schema, and that decision has not
been made.

## Audit instruction

When reviewing dead code:

1. Check this page first.
2. Treat the listed DWG text files and `dwg_text_*` tables as
   **known-inactive/reserved**, not as accidental dead code.
3. Do not remove them without an explicit product decision and a migration
   plan.
4. `tools/purge_dwg_text.py` itself is an **active operational tool** and
   must not be removed.
