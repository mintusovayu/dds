"""Короткоживущий per-worker кэш флагов поиска и native-файлов."""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from typing import Any

Flags = tuple[bool, bool, bool]


class SearchEnrichmentCache:
    """LRU+TTL кэш enrichment-данных результатов поиска."""

    def __init__(self, max_entries: int = 5000, ttl_seconds: float = 15.0) -> None:
        self._max_entries = max(1, max_entries)
        self._ttl = max(0.0, ttl_seconds)
        self._lock = threading.Lock()
        self._flags: OrderedDict[str, tuple[float, Flags]] = OrderedDict()
        self._native: OrderedDict[str, tuple[float, tuple[Any, ...]]] = OrderedDict()
        self.evictions = 0

    def get_flags(self, doc_id: str) -> Flags | None:
        with self._lock:
            item = self._flags.get(doc_id)
            if item is None:
                return None
            ts, value = item
            if self._ttl and time.monotonic() - ts > self._ttl:
                self._flags.pop(doc_id, None)
                return None
            self._flags.move_to_end(doc_id)
            return value

    def put_flags(self, doc_id: str, value: Flags) -> None:
        self._put(self._flags, doc_id, value)

    def get_native(self, doc_id: str) -> tuple[Any, ...] | None:
        with self._lock:
            item = self._native.get(doc_id)
            if item is None:
                return None
            ts, value = item
            if self._ttl and time.monotonic() - ts > self._ttl:
                self._native.pop(doc_id, None)
                return None
            self._native.move_to_end(doc_id)
            return value

    def put_native(self, doc_id: str, value: tuple[Any, ...]) -> None:
        self._put(self._native, doc_id, value)

    def _put(self, target: OrderedDict, doc_id: str, value: Any) -> None:
        with self._lock:
            target[doc_id] = (time.monotonic(), value)
            target.move_to_end(doc_id)
            while len(target) > self._max_entries:
                target.popitem(last=False)
                self.evictions += 1

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "flags": len(self._flags),
                "native": len(self._native),
                "max_entries": self._max_entries,
                "evictions": self.evictions,
            }

    def clear(self) -> None:
        with self._lock:
            self._flags.clear()
            self._native.clear()
