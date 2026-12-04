# Full effective corpus v2b — completed

```text
files_seen        39 981
parse_ok          39 959 (99.945%)
parse_failed          22
bytes_total       127 964 426 416 (~128 GB)
entities_total    1 576 221 237
text_entities     24 714 299
mtext_entities    30 336 378
attributes         4 572 080
dimensions         4 136 400
tables                84 356
inserts           46 113 673
nonempty_text     39 791 663
source_unchanged  true
```

Output: `.dwg-research/all-corpus-v2b/`
(`summary.json`, `results.jsonl`, `results.csv`, `failures.csv`).

Top failures: truncated/IO records; no source mutation.

This closes the Phase B data-run. Target indexing and paired
correlation remain Phase F/E deployment steps.

## Sample audit

11 `.dwg-samples` files were re-run with the current extractor.
All aggregate counters matched `results.jsonl` exactly (diff none).

Caveat: the corpus was produced before synthetic-handle/scene changes;
aggregate counts are valid, per-handle provenance needs a re-run/delta.
