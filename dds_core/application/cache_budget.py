"""Process-wide byte budget shared by in-memory caches."""

from __future__ import annotations

import os
import threading


class CacheBudget:
    """Atomic byte reservation shared by independent caches."""

    def __init__(self, limit_bytes: int | None = None, *, name: str = "cache") -> None:
        if limit_bytes is None:
            limit_bytes = int(os.environ.get("DDS_CACHE_BUDGET_MB", "384")) * 1024 * 1024
        self.limit_bytes = max(0, int(limit_bytes))
        self.name = name
        self._used = 0
        self._lock = threading.Lock()
        self.rejections = 0

    def reserve(self, size: int) -> bool:
        size = max(0, int(size))
        if self.limit_bytes <= 0:
            return True
        with self._lock:
            if self._used + size > self.limit_bytes:
                self.rejections += 1
                return False
            self._used += size
            return True

    def release(self, size: int) -> None:
        with self._lock:
            self._used = max(0, self._used - max(0, int(size)))

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "used": self._used,
                "limit": self.limit_bytes,
                "rejections": self.rejections,
            }
