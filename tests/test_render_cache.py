"""LRU-кэш PNG-рендеров."""

from __future__ import annotations

from dds_core.application.render_cache import PageRenderCache


def test_lru_hit_miss_and_eviction() -> None:
    cache = PageRenderCache(max_entries=2)
    assert cache.get(("hash", 0, 300)) is None
    cache.put(("hash", 0, 300), b"a")
    cache.put(("hash", 1, 300), b"b")
    assert cache.get(("hash", 0, 300)) == b"a"
    cache.put(("hash", 2, 300), b"c")
    assert len(cache) == 2
    assert cache.get(("hash", 1, 300)) is None
    assert cache.get(("hash", 0, 300)) == b"a"
    assert cache.hits == 2
    assert cache.misses == 2


def test_byte_budget_evicts_old_entries() -> None:
    cache = PageRenderCache(max_entries=10, max_bytes=10)
    cache.put(("hash", 0, 300), b"12345")
    cache.put(("hash", 1, 300), b"abcde")
    cache.put(("hash", 2, 300), b"XYZ12")
    assert len(cache) <= 2
    assert cache.get(("hash", 2, 300)) == b"XYZ12"


def test_same_page_rendered_once() -> None:
    import threading
    from concurrent.futures import ThreadPoolExecutor

    cache = PageRenderCache(max_entries=10)
    calls = 0
    lock = threading.Lock()

    def builder() -> bytes:
        nonlocal calls
        with lock:
            calls += 1
        return b"png"

    with ThreadPoolExecutor(max_workers=8) as pool:
        values = list(
            pool.map(
                lambda _: cache.get_or_build(("hash", 1, 300), builder),
                range(8),
            )
        )
    assert calls == 1
    assert all(v == b"png" for v in values)
