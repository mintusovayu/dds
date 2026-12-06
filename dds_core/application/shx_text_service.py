"""Enrich DWG scene text with SHX stroke paths (Phase 2)."""

from __future__ import annotations

import math
import threading
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import replace
from typing import Any, Protocol

from ..domain.dwg_scene import DwgSceneArtifact, DwgSceneEntity

_MAX_CACHE = 2048
_MAX_POINTS = 20_000


class IShxFontReader(Protocol):
    def text_path(self, name: str, text: str, height: float = 1.0) -> dict[str, Any]: ...


class ShxTextService:
    """Inject world-space stroke paths for styles mapped to SHX fonts.

    The reader is injected (``ShxFontReader`` in production) so this
    application service stays independent of the font parser.
    """

    def __init__(
        self,
        reader: IShxFontReader,
        style_map: Mapping[str, str],
        *,
        max_cache: int = _MAX_CACHE,
    ) -> None:
        self._reader = reader
        self._styles = {key.strip().lower(): value for key, value in style_map.items()}
        self._cache: OrderedDict[tuple[str, str, float], list[list[tuple[float, float]]]] = (
            OrderedDict()
        )
        self._max_cache = max(1, max_cache)
        self._cache_lock = threading.Lock()

    def __call__(self, artifact: DwgSceneArtifact) -> DwgSceneArtifact:
        if not self._styles:
            return artifact
        entities: list[DwgSceneEntity] = []
        changed = False
        for entity in artifact.entities:
            paths = self._paths_for(entity)
            if paths:
                entities.append(replace(entity, text_paths=tuple(tuple(points) for points in paths)))
                changed = True
            else:
                entities.append(entity)
        return replace(artifact, entities=tuple(entities)) if changed else artifact

    def _font_for(self, style: str | None) -> str | None:
        if not style:
            return None
        key = style.strip().lower()
        if key in self._styles:
            return self._styles[key]
        for alias, filename in self._styles.items():
            if alias and alias in key:
                return filename
        return None

    def _paths_for(self, entity: DwgSceneEntity) -> list[list[tuple[float, float]]] | None:
        geometry = entity.geometry
        if geometry.kind != "text" or not geometry.text or not geometry.anchor:
            return None
        if entity.text_paths:
            return [list(path) for path in entity.text_paths]
        font = self._font_for(entity.font.style if entity.font else None)
        if not font:
            return None
        height = float(geometry.height or 1.0)
        if not math.isfinite(height) or height <= 0.0:
            return None
        key = (font, geometry.text, height)
        with self._cache_lock:
            cached = self._cache.get(key)
            if cached is not None:
                self._cache.move_to_end(key)
        if cached is None:
            try:
                payload = self._reader.text_path(font, geometry.text, height)
            except Exception:
                return None
            points = payload.get("paths") or self._split(payload.get("points") or [], height)
            if not points or sum(len(path) for path in points) > _MAX_POINTS:
                return None
            cached = points
            with self._cache_lock:
                self._cache[key] = cached
                self._cache.move_to_end(key)
                if len(self._cache) > self._max_cache:
                    self._cache.popitem(last=False)
        layout = entity.text_layout
        width_factor = float(layout.width_factor) if layout and layout.width_factor else 1.0
        oblique = float(layout.oblique) if layout and layout.oblique else 0.0
        return self._transform(
            cached,
            geometry.anchor,
            float(geometry.rotation or 0.0),
            width_factor,
            oblique,
        )

    @staticmethod
    def _split(points: list[list[float]], height: float) -> list[list[tuple[float, float]]]:
        if len(points) < 2:
            return []
        paths: list[list[tuple[float, float]]] = []
        current: list[tuple[float, float]] = []
        previous: tuple[float, float] | None = None
        jump = max(height * 0.5, 1e-6)
        for raw in points:
            if len(raw) < 2:
                continue
            point = (float(raw[0]), float(raw[1]))
            if previous is not None and math.dist(previous, point) > jump:
                if len(current) >= 2:
                    paths.append(current)
                current = []
            current.append(point)
            previous = point
        if len(current) >= 2:
            paths.append(current)
        return paths

    @staticmethod
    def _transform(
        paths: list[list[tuple[float, float]]],
        anchor: tuple[float, float],
        rotation: float,
        width_factor: float = 1.0,
        oblique: float = 0.0,
    ) -> list[list[tuple[float, float]]]:
        cosine = math.cos(rotation)
        sine = math.sin(rotation)
        if not math.isfinite(width_factor) or width_factor == 0.0:
            width_factor = 1.0
        if not math.isfinite(oblique):
            oblique = 0.0
        shear = math.tan(max(-math.pi / 3, min(math.pi / 3, oblique)))
        ax, ay = anchor
        return [
            [
                (
                    ax + (x * width_factor + y * shear) * cosine - y * sine,
                    ay + (x * width_factor + y * shear) * sine + y * cosine,
                )
                for x, y in path
            ]
            for path in paths
        ]
