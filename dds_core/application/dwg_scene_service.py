"""Application service: cached, validated DWG viewer scenes."""

from __future__ import annotations

import threading
import time
import weakref
from collections import OrderedDict
from pathlib import Path

from ..domain.dwg import DwgExtractorError, DwgLimits
from ..domain.dwg_scene import (
    DwgSceneArtifact,
    IDwgSceneCache,
    IDwgSceneExtractor,
    ISceneEnricher,
)
from ..domain.scanning import IHasher
from .dwg_scene_spatial_index import DwgSceneSpatialIndex
from .dwg_scene_viewport_cache import DwgSceneViewportCache, SceneCacheKey


class DwgSceneError(RuntimeError):
    pass


class DwgSceneMetrics:
    """Process-local counters for viewer diagnostics."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._values: dict[str, int | float] = {}

    def incr(self, name: str, value: int = 1) -> None:
        with self._lock:
            self._values[name] = self._values.get(name, 0) + value

    def observe(self, name: str, value: float) -> None:
        with self._lock:
            self._values[name] = self._values.get(name, 0) + value

    def snapshot(self) -> dict[str, int | float]:
        with self._lock:
            return dict(self._values)


class DwgSceneService:
    def __init__(
        self,
        extractor: IDwgSceneExtractor,
        cache: IDwgSceneCache,
        hasher: IHasher,
        limits: DwgLimits,
        viewport_cache: DwgSceneViewportCache | None = None,
        text_renderer: ISceneEnricher | None = None,
    ) -> None:
        if extractor.extractor_version != cache.extractor_version:
            raise ValueError("scene extractor/cache version mismatch")
        self._extractor = extractor
        self._cache = cache
        self._hasher = hasher
        self._limits = limits
        self._viewport_cache = viewport_cache
        self._text_renderer = text_renderer
        self.metrics = DwgSceneMetrics()
        self._artifacts: OrderedDict[str, DwgSceneArtifact] = OrderedDict()
        self._indexes: OrderedDict[tuple[str, str], DwgSceneSpatialIndex] = OrderedDict()
        self._guard = threading.Lock()
        self._locks: weakref.WeakValueDictionary[str, threading.Lock] = (
            weakref.WeakValueDictionary()
        )

    @property
    def timeout_seconds(self) -> int:
        return self._limits.timeout_seconds

    def query(
        self,
        artifact: DwgSceneArtifact,
        layout: str,
        bbox: tuple[float, float, float, float] | None,
        limit: int,
        min_span: float = 0.0,
    ) -> tuple[DwgSceneArtifact, bool]:
        key: SceneCacheKey = (
            artifact.file_sha256,
            layout,
            bbox[0] if bbox else 0.0,
            bbox[1] if bbox else 0.0,
            bbox[2] if bbox else 0.0,
            bbox[3] if bbox else 0.0,
            limit,
            min_span,
        )
        if self._viewport_cache is not None:
            cached = self._viewport_cache.get(key)
            if cached is not None:
                self.metrics.incr("query_cache_hits")
                return cached
        self.metrics.incr("query_cache_misses")
        layout_artifact = artifact.for_layout(layout)
        candidates = None
        if bbox is not None:
            candidates = self._index_for(artifact, layout).query(bbox, layout=layout)
            self.metrics.incr("spatial_candidates", len(candidates))
        filtered = layout_artifact.filter_bbox(
            bbox, limit, min_span, candidates=candidates
        )
        self.metrics.incr("entities_returned", len(filtered[0].entities))
        if self._viewport_cache is not None:
            self._viewport_cache.put(key, filtered)
        return filtered

    def _index_for(
        self, artifact: DwgSceneArtifact, layout: str
    ) -> DwgSceneSpatialIndex:
        key = (artifact.file_sha256, layout)
        index = self._indexes.get(key)
        if index is None:
            index = DwgSceneSpatialIndex(artifact.for_layout(layout))
            self._indexes[key] = index
            self.metrics.incr("spatial_index_builds")
            if len(self._indexes) > 8:
                self._indexes.popitem(last=False)
        else:
            self._indexes.move_to_end(key)
        return index

    def extract(self, path: str) -> DwgSceneArtifact:
        source = Path(path)
        if not source.is_file():
            raise DwgSceneError(f"DWG not found: {path}")
        size = source.stat().st_size
        if size > self._limits.max_file_bytes:
            raise DwgSceneError("DWG exceeds viewer size limit")
        digest = self._hasher.compute_hash(str(source))
        with self._guard:
            lock = self._locks.get(digest)
            if lock is None:
                lock = threading.Lock()
                self._locks[digest] = lock
        with lock:
            memory = self._artifacts.get(digest)
            if memory is not None:
                self.metrics.incr("artifact_memory_hits")
                self._artifacts.move_to_end(digest)
                return memory
            self.metrics.incr("artifact_memory_misses")
            cached = self._cache.get(digest)
            if cached is not None and cached.extractor_version != self._extractor.extractor_version:
                cached = None
            if cached is not None:
                self.metrics.incr("extract_cache_hits")
                enriched = self._enrich(cached)
                if enriched is not cached:
                    self._cache.put(enriched)
                self._remember(enriched)
                return enriched
            self.metrics.incr("extract_cache_misses")
            try:
                artifact = self._extractor.extract(str(source), limits=self._limits)
            except DwgExtractorError as exc:
                raise DwgSceneError(str(exc)) from exc
            if artifact.file_sha256 != digest:
                raise DwgSceneError("scene SHA does not match source")
            artifact = self._enrich(artifact)
            self._cache.put(artifact)
            self._remember(artifact)
            return artifact

    def _remember(self, artifact: DwgSceneArtifact) -> None:
        self._artifacts[artifact.file_sha256] = artifact
        self._artifacts.move_to_end(artifact.file_sha256)
        if len(self._artifacts) > 8:
            self._artifacts.popitem(last=False)

    def _enrich(self, artifact: DwgSceneArtifact) -> DwgSceneArtifact:
        if self._text_renderer is None:
            return artifact
        started = time.perf_counter()
        enriched = self._text_renderer(artifact)
        self.metrics.observe("enrich_seconds", time.perf_counter() - started)
        self.metrics.incr("enriched_scenes")
        return enriched
