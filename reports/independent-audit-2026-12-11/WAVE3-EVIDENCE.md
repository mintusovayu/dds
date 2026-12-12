# Wave 3 evidence — data truth

## Changes

- `SqliteIndexWriter` preserves `documents.doc_title` on reindex by
  upserting the document row instead of delete+insert.
- Document-level FTS body includes `doc_title`, so a reindexed title
  remains searchable.
- `RbDocCardImporter.apply()` refreshes `document_search_fts` for every
  changed document after title updates.
- Module-filter count and q1 use distinct document IDs to avoid duplicate
  docs and inflated totals.
- Tests:
  - `tests/test_sqlite_index_writer.py`
  - `tests/test_rb_doc_card_importer.py`
  - `tests/test_fts5_search_backend.py`
  - `tests/test_query_plans.py`

## Verification

```text
pytest tests: 1853 passed, 4 skipped, 8 warnings
ruff: PASS
mypy (396 files): PASS
aspects: 25/25
behavior: 25/25
quality gates: PASS
markdown links: PASS
```

Evidence: `pytest-wave3-final.log`.

## Release 1.4.21

```text
dist/dds-1.4.21.zip
sha256: 51515484ef8a5486e8cb98e90d7634a617f6021de48dfc81a33cb031c1f187b4
```
