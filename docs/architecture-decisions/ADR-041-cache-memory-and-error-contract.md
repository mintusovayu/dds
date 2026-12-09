# ADR-041: Cache, memory and preview error contract

## Context

DDS handles PDF, OOXML, DWG and archive data supplied by an external
read-only corpus.  A malformed or highly compressed file must not be
able to exhaust process memory or turn a recoverable preview failure into
an opaque HTTP 500.  The 2026-12-09 audit found unbounded archive reads,
no OOXML decompression budget, a buffered xz backup and incomplete
fallback paths.

## Decision

### Archive and OOXML input

- Archive listing and extraction are bounded by entry count, total
  uncompressed size, per-entry size, compression ratio and time.
- An archive is hashed and read in chunks; it is never loaded whole.
- External 7z/unrar output is streamed and killed on limit/timeout.
- OOXML containers are preflighted before mammoth/openpyxl/xlrd.
- Absolute, UNC, drive and `..` archive names are rejected.
- Encrypted and symlink archive entries are rejected.

### Caches

- Every cache has an entry or byte budget.
- Render cache cleanup enforces TTL and byte limits, periodically in the
  render worker.
- Archive cache cleanup runs on extraction/listing.
- Cache statistics expose hits, misses, evictions and bytes.

### Memory

- `DDS_MEMORY_LIMIT_MB` enables a process RSS guard on POSIX and Windows.
- Preview/render requests over the limit return 503, not OOM.
- PDF render is additionally bounded by DPI, pixel count and semaphore.

### Errors and fallback

- `ApiError` responses contain a stable `code` and `X-Correlation-ID`.
- Path, PDF, Office and archive routes map expected failures to
  403/404/413/422/504 instead of 500.
- Preview failures fall back to download or text where available.
- DWG scene failures offer PDF render fallback.

## Consequences

- Legitimate junction-based PlotFiles require an explicit
  `DDS_RD_TRUSTED_PREFIXES` entry.
- Very large archives/OOXML files are rejected rather than partially
  processed.
- New error paths must add an `ErrorCode` and a regression test.
- Cache eviction metrics are part of diagnostics.

## Verification

- `tests/test_archive_service.py`
- `tests/test_native_preview_service.py`
- `tests/test_memory_guard.py`
- `tests/test_cache_metrics.py`
- `tests/test_api_error_codes.py`
- `tests/test_aggressive_inputs.py`
- full `pytest tests` and smoke.
