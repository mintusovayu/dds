# D-01 / D-04: implementation and 17 GB migration evidence

## Decision

- Schema **v30**.
- `page_text` stores only original `text_content`; `normalized_text`
  removed.
- `text_index_fts` is contentless FTS5 (`content=''`,
  `contentless_delete=1`) with rowid = `page_text.rowid`.
- `document_search_fts` is contentless doc-level FTS with rowid =
  `documents.rowid`; body = normalized path + page texts.
- Search: doc-level count/top-N; page-hits/snippets from
  `page_text`; no GROUP BY over matched pages for count.

## Migration rehearsal

Source: copy of the local schema29 DB (154060 documents,
2,293,577 page_text rows).

```text
before schema: 29
after schema:  30
migration:     809.85 s
quick_check:   ok
page_text:     2,293,577
documents:     154,060
```

Archive sizes after checkpoint/VACUUM:

```text
old DB:                 17,757,429,760 bytes (~16.5 GiB)
new DB:                 13,097,123,840 bytes (~12.2 GiB)
old page_text table:   11,603 MB
new page_text table:    6,615 MB
new text_index_fts:     1,645 MB
new document_search_fts:1,312 MB
freelist after VACUUM:  0
```

Actual new size measured by `ls` after VACUUM is reported separately in
the execution log; the important result is that the normalized copy
was removed and free pages were reclaimed.

## Search checks on the migrated copy

```text
гидро     448 docs, 44.2 ms, 10 returned, snippets ok
корпус   9700 docs, 74.1 ms
EC-423-1  477 docs, 96.1 ms
насос    6270 docs, 42.4 ms
deep offset 100 + limit 50: 14.8 ms
```

Old page FTS distinct counts for `гидpo` and `kopпyc` are 448 and
9700, matching the new doc-level counts.

## Migration tool

```text
tools/migrate_v30.py --db ... --apply [--vacuum]
```

It requires schema 29, creates a compressed backup before migration,
and does not run without `--apply`.

## Tests

- `tests/test_d01_d04_schema.py`: v29→v30, contentless delete/reindex,
  doc-level FTS one row per doc, CLI backup.
- `tests/test_query_plans.py`: doc-level COUNT/top-N, no page GROUP BY.
- Full unit suite: 1217 passed.

## Target result

Target migration completed successfully:

```text
schema: 30
documents: 154311
page_text: 2294601
DB: 14,488,043,520 bytes
pre-v30: 19,265,601,536 bytes
quick_check: ok
integrity_check: ok
freelist_count: 0
```

Target dump retains `text_index_fts` and `document_search_fts`;
`page_text` has no `normalized_text` in schema v30.

## Keyset cursor (D-01 completion)

Implemented after the v30 rollout:

- `SearchFilters.cursor` / API `cursor` and `next_cursor`;
- keyset predicate `(rank > c.rank OR (rank = c.rank AND doc_id > c.doc_id))`;
- cursor is used for relevance sorting; page-number jumps keep offset fallback;
- frontend stores cursors per page and uses the cursor for the next page.

Integration check on the migrated 2.29M-page copy:

```text
first page: 3 docs, next_cursor=true
second page: 3 docs, disjoint=true
10 sequential pages (50 docs/page): 550 docs, ~432 ms/page
```

Automated tests:

- cursor encode/decode;
- invalid cursor falls back to offset;
- disjoint cursor pages;
- full unit suite 1219 passed.
