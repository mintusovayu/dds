"""Кэш/ single-flight результатов поиска при конкурентных запросах."""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from dds_core.application.search_engine import SearchEngine
from dds_core.domain.models import SearchFilters


class _Backend:
    def __init__(self) -> None:
        self.calls = 0
        self.lock = threading.Lock()

    def search(self, **kwargs: Any) -> list:
        return []

    def search_with_count(self, **kwargs: Any) -> tuple[list, int]:
        with self.lock:
            self.calls += 1
        time.sleep(0.05)
        return [], 0

    def get_capabilities(self) -> set[str]:
        return set()


class _Repo:
    pass


def test_same_query_cached_and_single_flight() -> None:
    backend = _Backend()
    engine = SearchEngine(backend, _Repo())  # type: ignore[arg-type]
    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(
            pool.map(
                lambda _: engine.search_with_count("process", SearchFilters()),
                range(10),
            )
        )
    assert backend.calls == 1
    assert all(item == ([], 0) for item in results)
    engine.search_with_count("process", SearchFilters())
    assert backend.calls == 1
    engine.invalidate_search_cache()
    engine.search_with_count("process", SearchFilters())
    assert backend.calls == 2


def test_different_filters_not_cached_together() -> None:
    backend = _Backend()
    engine = SearchEngine(backend, _Repo())  # type: ignore[arg-type]
    engine.search_with_count("process", SearchFilters(object_code="1"))
    engine.search_with_count("process", SearchFilters(object_code="2"))
    assert backend.calls == 2
