"""Кэш enrichment-данных поиска."""

from __future__ import annotations

import time

from dds_core.application.search_enrichment_cache import SearchEnrichmentCache


def test_flags_and_native_cache_hit() -> None:
    cache = SearchEnrichmentCache(max_entries=2, ttl_seconds=60)
    cache.put_flags("d1", (True, False, True))
    cache.put_native("d1", ("path", "name", "dxf"))
    assert cache.get_flags("d1") == (True, False, True)
    assert cache.get_native("d1") == ("path", "name", "dxf")
    assert cache.get_flags("missing") is None


def test_cache_expires() -> None:
    cache = SearchEnrichmentCache(max_entries=2, ttl_seconds=0.01)
    cache.put_flags("d1", (True, False, False))
    time.sleep(0.02)
    assert cache.get_flags("d1") is None


def test_cache_evicts_lru() -> None:
    cache = SearchEnrichmentCache(max_entries=2, ttl_seconds=60)
    cache.put_flags("a", (True, False, False))
    cache.put_flags("b", (False, True, False))
    cache.get_flags("a")
    cache.put_flags("c", (False, False, True))
    assert cache.get_flags("b") is None
    assert cache.get_flags("a") is not None
    assert cache.get_flags("c") is not None
