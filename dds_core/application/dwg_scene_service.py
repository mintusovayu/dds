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


class DwgSceneNotFoundError(DwgSceneError):
    pass


class DwgSceneTooLargeError(DwgSceneError):
    pass


class DwgSceneTimeoutError(DwgSceneError):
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
    _MAX_ARTIFACTS = 8
    _MAX_ARTIFACT_BYTES = 512 * 1024 * 1024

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
        self._artifact_weights: dict[str, int] = {}
        self._artifact_bytes = 0
        self._sha_cache: OrderedDict[tuple[str, int, int], str] = OrderedDict()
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
            bbox[0] if bbox else None,
            bbox[1] if bbox else None,
            bbox[2] if bbox else None,
            bbox[3] if bbox else None,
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
            candidates = self._index_for(
                artifact, layout, layout_artifact
            ).query(bbox, layout=layout)
            self.metrics.incr("spatial_candidates", len(candidates))
        filtered = layout_artifact.filter_bbox(
            bbox, limit, min_span, candidates=candidates
        )
        self.metrics.incr("entities_returned", len(filtered[0].entities))
        if self._viewport_cache is not None:
            self._viewport_cache.put(key, filtered)
        return filtered

    def _index_for(
        self,
        artifact: DwgSceneArtifact,
        layout: str,
        layout_artifact: DwgSceneArtifact | None = None,
    ) -> DwgSceneSpatialIndex:
        key = (artifact.file_sha256, layout)
        with self._guard:
            index = self._indexes.get(key)
            if index is not None:
                self._indexes.move_to_end(key)
                return index
        candidate = DwgSceneSpatialIndex(layout_artifact or artifact.for_layout(layout))
        with self._guard:
            index = self._indexes.get(key)
            if index is None:
                self._indexes[key] = candidate
                self.metrics.incr("spatial_index_builds")
                if len(self._indexes) > 8:
                    self._indexes.popitem(last=False)
                return candidate
            self._indexes.move_to_end(key)
            return index

    def extract(self, path: str) -> DwgSceneArtifact:
        source = Path(path)
        if not source.is_file():
            raise DwgSceneNotFoundError("DWG not found")
        try:
            stat = source.stat()
        except OSError as exc:
            raise DwgSceneError("cannot stat DWG") from exc
        size = stat.st_size
        if size > self._limits.max_file_bytes:
            raise DwgSceneTooLargeError("DWG exceeds viewer size limit")
        sha_key = (str(source.resolve()), size, stat.st_mtime_ns)
        with self._guard:
            digest = self._sha_cache.get(sha_key)
            if digest is not None:
                self._sha_cache.move_to_end(sha_key)
        if digest is None:
            digest = self._hasher.compute_hash(str(source))
            with self._guard:
                self._sha_cache[sha_key] = digest
                if len(self._sha_cache) > 256:
                    self._sha_cache.popitem(last=False)
        with self._guard:
            lock = self._locks.get(digest)
            if lock is None:
                lock = threading.Lock()
                self._locks[digest] = lock
        with lock:
            with self._guard:
                memory = self._artifacts.get(digest)
                if memory is not None:
                    self._artifacts.move_to_end(digest)
                    self.metrics.incr("artifact_memory_hits")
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
                if "timed out" in str(exc).lower():
                    raise DwgSceneTimeoutError("DWG scene extraction timed out") from exc
                raise DwgSceneError("DWG scene extraction failed") from exc
            if artifact.file_sha256 != digest:
                raise DwgSceneError("scene SHA does not match source")
            artifact = self._enrich(artifact)
            self._cache.put(artifact)
            self._remember(artifact)
            return artifact

    @staticmethod
    def _artifact_weight(artifact: DwgSceneArtifact) -> int:
        return 1024 + len(artifact.entities) * 4096

    def _remember(self, artifact: DwgSceneArtifact) -> None:
        weight = self._artifact_weight(artifact)
        with self._guard:
            old = self._artifacts.pop(artifact.file_sha256, None)
            if old is not None:
                self._artifact_bytes -= self._artifact_weights.pop(
                    artifact.file_sha256, 0
                )
            self._artifacts[artifact.file_sha256] = artifact
            self._artifact_weights[artifact.file_sha256] = weight
            self._artifact_bytes += weight
            while (
                len(self._artifacts) > self._MAX_ARTIFACTS
                or (self._artifact_bytes > self._MAX_ARTIFACT_BYTES and len(self._artifacts) > 1)
            ):
                removed, _ = self._artifacts.popitem(last=False)
                self._artifact_bytes -= self._artifact_weights.pop(removed, 0)

    def _enrich(self, artifact: DwgSceneArtifact) -> DwgSceneArtifact:
        if self._text_renderer is None:
            return artifact
        started = time.perf_counter()
        enriched = self._text_renderer(artifact)
        self.metrics.observe("enrich_seconds", time.perf_counter() - started)
        self.metrics.incr("enriched_scenes")
        return enriched
