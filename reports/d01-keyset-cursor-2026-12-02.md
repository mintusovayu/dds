# D-01: keyset cursor implementation

## API

`GET /api/search` accepts an opaque `cursor` and returns `next_cursor`
for relevance-sorted doc-level search.

Cursor payload (internal, URL-safe base64 JSON):

```json
{"rank": -10.8, "doc_id": "0c39..."}
```

The backend uses:

```sql
WHERE rank > ? OR (rank = ? AND doc_id > ?)
ORDER BY rank, doc_id
LIMIT ?
```

`OFFSET` is ignored for cursor requests. Page-number jumps keep the
offset fallback for compatibility.

## Frontend

- search.js stores cursors per page;
- the first page is offset-based;
- "След." requests the next page with the opaque cursor;
- direct page-number jumps still use offset.

## Evidence

Migrated 2.29M-page copy:

```text
first page:   3 docs, next_cursor=true
second page:  3 docs, disjoint=true
10 sequential pages of 50 docs: 550 docs, ~432 ms/page
```

Frontend Playwright check: clicking "След." produced a URL containing
`cursor=...` and page 2.

## Tests

- `tests/test_d01_d04_schema.py`: encode/decode, disjoint pages,
  invalid cursor fallback.
- Full unit suite: **1219 passed**.
- Smoke: **94 passed**.

## Target verification

Release 1.1.92 is live on target (schema 30 unchanged):

```text
/api/readyz 200
schema_version 30
documents 154311
```

Direct API check:

```text
next_cursor=true
second cursor page disjoint=true
```

Frontend check:

```text
click "След." → page 2, request URL contains cursor=...
```
