"""LRU-кэш готовых PNG-рендеров страниц."""

from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Callable

from .cache_budget import CacheBudget


class PageRenderCache:
    """Потокобезопасный LRU-кэш PNG по ключу (file_hash, page, dpi).

    Инвалидация — по ``file_hash``: переиндексация файла меняет хеш,
    поэтому старые изображения становятся недостижимыми и вытесняются.
    """

    def __init__(
        self,
        max_entries: int = 32,
        max_bytes: int = 128 * 1024 * 1024,
        budget: CacheBudget | None = None,
    ) -> None:
        self._max_entries = max(1, int(max_entries))
        self._max_bytes = max(1, int(max_bytes))
        self._budget = budget
        self._bytes = 0
        self._items: OrderedDict[tuple[str, int, int], bytes] = OrderedDict()
        self._lock = threading.Lock()
        self._build_locks: dict[tuple[str, int, int], threading.Lock] = {}
        self._build_locks_guard = threading.Lock()
        self.hits = 0
        self.misses = 0
        self.evictions = 0

    def get(self, key: tuple[str, int, int]) -> bytes | None:
        with self._lock:
            value = self._items.get(key)
            if value is None:
                self.misses += 1
                return None
            self._items.move_to_end(key)
            self.hits += 1
            return value

    def put(self, key: tuple[str, int, int], value: bytes) -> None:
        if len(value) > self._max_bytes:
            return
        if self._budget is not None and not self._budget.reserve(len(value)):
            return
        with self._lock:
            old = self._items.pop(key, None)
            if old is not None:
                self._bytes -= len(old)
                if self._budget is not None:
                    self._budget.release(len(old))
            self._items[key] = value
            self._bytes += len(value)
            self._items.move_to_end(key)
            while len(self._items) > self._max_entries or self._bytes > self._max_bytes:
                _, evicted = self._items.popitem(last=False)
                self._bytes -= len(evicted)
                if self._budget is not None:
                    self._budget.release(len(evicted))
                self.evictions += 1

    def get_or_build(
        self,
        key: tuple[str, int, int],
        builder: Callable[[], bytes],
    ) -> bytes:
        """Возвращает PNG, выполняя рендер не более одного раза."""
        cached = self.get(key)
        if cached is not None:
            return cached
        with self._build_locks_guard:
            lock = self._build_locks.setdefault(key, threading.Lock())
        try:
            with lock:
                cached = self.get(key)
                if cached is not None:
                    return cached
                value = builder()
                self.put(key, value)
                return value
        finally:
            with self._build_locks_guard:
                if self._build_locks.get(key) is lock:
                    self._build_locks.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            if self._budget is not None:
                self._budget.release(self._bytes)
            self._items.clear()
            self._bytes = 0

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)

    def stats(self) -> dict[str, int]:
        """Return cache occupancy and hit/eviction counters."""
        with self._lock:
            return {
                "entries": len(self._items),
                "bytes": self._bytes,
                "max_entries": self._max_entries,
                "max_bytes": self._max_bytes,
                "hits": self.hits,
                "misses": self.misses,
                "evictions": self.evictions,
            }
