"""Uniform-grid spatial index for DWG scene entities."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from ...domain.dwg_scene import DwgSceneArtifact, DwgSceneEntity


@dataclass(frozen=True)
class _GridKey:
    x: int
    y: int


class DwgSceneSpatialIndex:
    """Deterministic grid index; suitable for bbox/tile candidate pruning."""

    _MAX_QUERY_CELLS = 4096
    _MAX_ENTITY_CELLS = 256

    def __init__(self, artifact: DwgSceneArtifact, *, target_cells: int = 64) -> None:
        extents = artifact.extents
        if extents is None or len(extents) != 6:
            width = height = 1.0
            min_x = min_y = 0.0
        else:
            min_x, min_y, max_x, max_y = extents[0], extents[1], extents[3], extents[4]
            width = max(1e-9, max_x - min_x)
            height = max(1e-9, max_y - min_y)
        side = max(math.sqrt(width * height / max(1, target_cells)), 1e-9)
        self._min_x = min_x
        self._min_y = min_y
        self._side = side
        self._buckets: dict[tuple[int, int], list[DwgSceneEntity]] = defaultdict(list)
        self._unbucketed: list[DwgSceneEntity] = []
        self._all = list(artifact.entities)
        for entity in artifact.entities:
            bbox = entity.bbox
            if bbox is None or len(bbox) != 6:
                continue
            if not all(math.isfinite(value) for value in bbox):
                self._unbucketed.append(entity)
                continue
            x0, y0, x1, y1 = self._range(bbox)
            if (x1 - x0 + 1) * (y1 - y0 + 1) > self._MAX_ENTITY_CELLS:
                self._unbucketed.append(entity)
                continue
            for x in range(x0, x1 + 1):
                for y in range(y0, y1 + 1):
                    self._buckets[(x, y)].append(entity)

    def _range(self, bbox: Iterable[float]) -> tuple[int, int, int, int]:
        values = list(bbox)
        min_x = math.floor((values[0] - self._min_x) / self._side)
        min_y = math.floor((values[1] - self._min_y) / self._side)
        max_x = math.floor((values[3] - self._min_x) / self._side)
        max_y = math.floor((values[4] - self._min_y) / self._side)
        return min_x, min_y, max_x, max_y

    def query(
        self,
        bbox: tuple[float, float, float, float],
        *,
        layout: str | None = None,
    ) -> list[DwgSceneEntity]:
        min_x, min_y, max_x, max_y = bbox
        if not all(math.isfinite(value) for value in bbox):
            return [entity for entity in self._all if layout is None or entity.layout == layout]
        x0 = math.floor((min_x - self._min_x) / self._side)
        y0 = math.floor((min_y - self._min_y) / self._side)
        x1 = math.floor((max_x - self._min_x) / self._side)
        y1 = math.floor((max_y - self._min_y) / self._side)
        if (x1 - x0 + 1) * (y1 - y0 + 1) > self._MAX_QUERY_CELLS:
            return [entity for entity in self._all if layout is None or entity.layout == layout]
        seen: set[str] = set()
        result: list[DwgSceneEntity] = []
        for x in range(x0, x1 + 1):
            for y in range(y0, y1 + 1):
                for entity in self._buckets.get((x, y), ()):
                    if entity.handle in seen:
                        continue
                    if layout is not None and entity.layout != layout:
                        continue
                    seen.add(entity.handle)
                    result.append(entity)
        for entity in self._unbucketed:
            if entity.handle in seen:
                continue
            if layout is not None and entity.layout != layout:
                continue
            seen.add(entity.handle)
            result.append(entity)
        return result

    @property
    def cells(self) -> int:
        return len(self._buckets)
