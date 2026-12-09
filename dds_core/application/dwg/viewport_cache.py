"""Bounded LRU for filtered DWG scene viewports."""

from __future__ import annotations

import threading
from collections import OrderedDict

from ...domain.dwg_scene import DwgSceneArtifact

type SceneCacheKey = tuple[
    str, str, float | None, float | None, float | None, float | None, int, float
]


class DwgSceneViewportCache:
    """Thread-safe LRU keyed by SHA/layout/bbox/limit/min_span."""

    def __init__(self, max_entries: int = 256, max_bytes: int = 64 * 1024 * 1024) -> None:
        if max_entries <= 0:
            raise ValueError("max_entries must be positive")
        if max_bytes <= 0:
            raise ValueError("max_bytes must be positive")
        self._max_entries = max_entries
        self._max_bytes = max_bytes
        self._items: OrderedDict[SceneCacheKey, tuple[DwgSceneArtifact, bool]] = OrderedDict()
        self._weights: dict[SceneCacheKey, int] = {}
        self._bytes = 0
        self._lock = threading.Lock()

    @property
    def max_entries(self) -> int:
        return self._max_entries

    def get(self, key: SceneCacheKey) -> tuple[DwgSceneArtifact, bool] | None:
        with self._lock:
            value = self._items.get(key)
            if value is None:
                return None
            self._items.move_to_end(key)
            return value

    def put(self, key: SceneCacheKey, value: tuple[DwgSceneArtifact, bool]) -> None:
        weight = _estimate_bytes(value[0])
        with self._lock:
            old = self._items.get(key)
            if old is not None:
                self._bytes -= self._weights.get(key, 0)
            self._items[key] = value
            self._weights[key] = weight
            self._bytes += weight
            self._items.move_to_end(key)
            while (
                len(self._items) > self._max_entries
                or (self._bytes > self._max_bytes and len(self._items) > 1)
            ):
                removed, _ = self._items.popitem(last=False)
                self._bytes -= self._weights.pop(removed, 0)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self._weights.clear()
            self._bytes = 0

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)


def _estimate_bytes(artifact: DwgSceneArtifact) -> int:
    # Conservative: frozen dataclasses/tuples/strings dominate the actual
    # footprint; 4 KiB/entity avoids the historical 7-12x undercount.
    return 1024 + len(artifact.entities) * 4096 + sum(
        len(entity.handle) + len(entity.layer) + len(entity.color)
        for entity in artifact.entities
    )
