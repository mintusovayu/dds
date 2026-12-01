"""Single-flight построения WordIndex для одинаковых страниц."""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor

from dds_core.application.word_index_cache import WordIndexCache
from dds_core.domain.models import WordIndex


def test_same_page_built_once() -> None:
    cache = WordIndexCache(max_size=10)
    calls = 0
    lock = threading.Lock()

    def builder() -> WordIndex:
        nonlocal calls
        with lock:
            calls += 1
        time.sleep(0.1)
        return WordIndex(
            by_normalized={},
            by_line={},
            page_width=100.0,
            page_height=100.0,
            rotation=0,
        )

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(
            pool.map(
                lambda _: cache.get_or_build("doc", 1, "hash", builder),
                range(10),
            )
        )
    assert calls == 1
    assert len(results) == 10
    assert all(r is results[0] for r in results)
