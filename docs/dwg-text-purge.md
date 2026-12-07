# DWG text purge: target database cleanup

## Что было измерено на target

Target DB: `C:\DDS\app\dds_base\dds_database.db`.

```text
DB size:                 34 369 957 888 bytes (32.01 GiB)
page size / page count:  4096 / 8 391 103
documents:               156 575
dwg_text_documents:      37 623
dwg_text_units:          36 960 985
dwg_text_fts:            36 960 985
schema_version:          32
```

DWG text data was added later; before it the DB was below 15 GB. The
three tables above are the added bulk:

- `dwg_text_documents` — per-DWG effectiveness metrics;
- `dwg_text_units` — extracted text units;
- `dwg_text_fts` — FTS5 index over those units.

PDF text (`page_text`, `text_index_fts`, `document_search_fts`), document
metadata, tags, relations and TQR data are **not** touched.

## Script

`tools/purge_dwg_text.py` deletes only the three DWG text tables' rows.
It does not run `DROP TABLE` or change columns/indexes/schema version.
The existing `dwg_text_units_delete_fts` trigger is dropped and recreated
unchanged inside the same transaction to avoid 36 million trigger calls.

Default is dry-run. Deletion requires `--apply --yes`.

## Target runbook

**Before running the purge, deploy DDS 1.2.56 or newer.** That version
makes DWG text extraction opt-in:

```text
DDS_DWG_TEXT_INDEXING=0   # default; no DWG text is written
```

The old 1.2.52 code would re-index up to 100 DWG documents at every
startup. With 1.2.56 the three DWG text tables stay empty after the
purge. If DWG text extraction is ever needed again, set
`DDS_DWG_TEXT_INDEXING=1` explicitly.

1. Stop DDS. A backup is **not** created by this script, per the
   operational constraint that there is not enough free space for a
   second copy.
   - Make sure the existing external backup/snapshot is acceptable.
2. Check free space: VACUUM needs roughly the current DB size.
3. Dry-run:

```powershell
.venv\Scripts\python.exe tools\purge_dwg_text.py `
  --db C:\DDS\app\dds_base\dds_database.db
```

4. Apply:

```powershell
.venv\Scripts\python.exe tools\purge_dwg_text.py `
  --db C:\DDS\app\dds_base\dds_database.db `
  --apply --yes
```

5. Start DDS and verify:

```powershell
curl.exe -s http://127.0.0.1:8000/api/healthz
curl.exe -s http://127.0.0.1:8000/api/readyz
```

After the operation:

- `dwg_text_*` tables remain present, with zero rows;
- PDF search, document cards, tags, relations and TQR remain intact;
- DWG text search returns no results;
- VACUUM reclaims file space without schema changes;
- 1.2.56 keeps DWG text indexing disabled by default, so the deleted
  data is not recreated on the next scan/startup.
