"""Cache eviction metrics."""

from __future__ import annotations

from dds_core.application.render_cache import PageRenderCache
from dds_core.application.search_enrichment_cache import SearchEnrichmentCache
from dds_core.application.word_index_cache import WordIndexCache


def test_render_cache_reports_evictions() -> None:
    cache = PageRenderCache(max_entries=1, max_bytes=10_000)
    cache.put(("a", 0, 96), b"a")
    cache.put(("b", 0, 96), b"b")
    stats = cache.stats()
    assert stats["entries"] == 1
    assert stats["evictions"] == 1
    assert stats["bytes"] == 1


def test_word_index_cache_reports_evictions() -> None:
    cache = WordIndexCache(max_size=1)
    cache.put("a", 0, "h", object())  # type: ignore[arg-type]
    cache.put("b", 0, "h", object())  # type: ignore[arg-type]
    assert cache.get_stats()["evictions"] == 1


def test_search_enrichment_cache_reports_evictions() -> None:
    cache = SearchEnrichmentCache(max_entries=1)
    cache.put_flags("a", (True, False, False))
    cache.put_flags("b", (True, False, False))
    assert cache.stats()["evictions"] == 1


def test_word_index_cache_respects_byte_budget() -> None:
    cache = WordIndexCache(max_size=10, max_bytes=1)
    cache.put("a", 0, "h", object())  # type: ignore[arg-type]
    cache.put("b", 0, "h", object())  # type: ignore[arg-type]
    stats = cache.get_stats()
    assert stats["size"] == 1


def test_disk_render_cache_cleanup_by_age(tmp_path) -> None:
    from dds_core.infrastructure.disk_render_cache import DiskRenderCache

    cache = DiskRenderCache(tmp_path, max_bytes=1024)
    path = cache._path("key")
    path.parent.mkdir(parents=True)
    path.write_bytes(b"png")
    import os
    import time

    old = time.time() - 10
    os.utime(path, (old, old))
    assert cache.cleanup(max_age_seconds=1) == 1
    assert not path.exists()
