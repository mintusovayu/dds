"""Application service: cached, validated DWG viewer scenes."""

from __future__ import annotations

import os
import threading
import time
import weakref
from collections import OrderedDict
from pathlib import Path

from ...domain.dwg import DwgExtractorError, DwgLimits
from ...domain.dwg_scene import (
    DwgSceneArtifact,
    IDwgSceneCache,
    IDwgSceneExtractor,
    ISceneEnricher,
)
from ...domain.scanning import IHasher
from .spatial_index import DwgSceneSpatialIndex
from .viewport_cache import DwgSceneViewportCache, SceneCacheKey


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
    _MAX_ARTIFACT_BYTES = 2 * 1024 * 1024 * 1024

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
        self._layouts: OrderedDict[tuple[str, str], DwgSceneArtifact] = OrderedDict()
        self._layout_scenes: OrderedDict[tuple[str, str], DwgSceneArtifact] = OrderedDict()
        self._layout_weights: dict[tuple[str, str], int] = {}
        self._layout_bytes = 0
        self._guard = threading.Lock()
        self._locks: weakref.WeakValueDictionary[str, threading.Lock] = (
            weakref.WeakValueDictionary()
        )

    def extract_layout(self, path: str, layout: str) -> DwgSceneArtifact:
        """Extract only one layout from the sidecar, cached by SHA+layout."""
        from pathlib import Path

        source = Path(path)
        if not source.is_file():
            raise DwgSceneNotFoundError(f"DWG file not found: {source}")
        try:
            stat = source.stat()
        except OSError as exc:
            raise DwgSceneError("cannot stat DWG") from exc
        if stat.st_size > self._limits.max_file_bytes:
            raise DwgSceneTooLargeError("DWG exceeds viewer size limit")
        digest = self._digest_for(source, stat)
        key = (digest, layout)
        with self._guard:
            cached = self._layout_scenes.get(key)
            if cached is not None:
                self._layout_scenes.move_to_end(key)
                return cached
            lock = self._locks.get(f"{digest}:{layout}")
            if lock is None:
                lock = threading.Lock()
                self._locks[f"{digest}:{layout}"] = lock
        with lock:
            with self._guard:
                cached = self._layout_scenes.get(key)
                if cached is not None:
                    return cached
            get_layout = getattr(self._cache, "get_layout", None)
            if callable(get_layout):
                disk_cached = get_layout(digest, layout)
                if disk_cached is not None:
                    enriched = self._enrich(disk_cached)
                    put_layout = getattr(self._cache, "put_layout", None)
                    if enriched is not disk_cached and callable(put_layout):
                        try:
                            put_layout(enriched, layout)
                        except OSError:
                            pass
                    with self._guard:
                        self._layout_scenes[key] = enriched
                        self._layout_weights[key] = self._artifact_weight(enriched)
                        self._layout_bytes += self._layout_weights[key]
                    return enriched
            extractor_layout = None if layout in {"", "auto"} else layout
            try:
                artifact = self._extractor.extract(
                    str(source), limits=self._limits, layout=extractor_layout
                )
            except DwgExtractorError as exc:
                if "timed out" in str(exc).lower():
                    raise DwgSceneTimeoutError("DWG scene extraction timed out") from exc
                raise DwgSceneError(f"DWG scene extraction failed: {exc}") from exc
            if artifact.file_sha256 != digest:
                raise DwgSceneError("scene SHA does not match source")
            artifact = self._enrich(artifact)
            put_layout = getattr(self._cache, "put_layout", None)
            if callable(put_layout):
                try:
                    put_layout(artifact, layout)
                except OSError:
                    pass
            weight = self._artifact_weight(artifact)
            with self._guard:
                old = self._layout_scenes.pop(key, None)
                if old is not None:
                    self._layout_bytes -= self._layout_weights.pop(key, 0)
                self._layout_scenes[key] = artifact
                self._layout_weights[key] = weight
                self._layout_bytes += weight
                self._layout_scenes.move_to_end(key)
                while len(self._layout_scenes) > 8 or (
                    self._artifact_bytes + self._layout_bytes > self._MAX_ARTIFACT_BYTES
                    and len(self._layout_scenes) > 1
                ):
                    removed, _ = self._layout_scenes.popitem(last=False)
                    self._layout_bytes -= self._layout_weights.pop(removed, 0)
            return artifact

    @property
    def limits(self) -> DwgLimits:
        return self._limits

    @property
    def timeout_seconds(self) -> int:
        return self._limits.timeout_seconds

    def layout_artifact(self, artifact: DwgSceneArtifact, layout: str) -> DwgSceneArtifact:
        """Return a cached per-layout projection of ``artifact``."""
        key = (artifact.file_sha256, layout)
        with self._guard:
            cached = self._layouts.get(key)
            if cached is not None:
                self._layouts.move_to_end(key)
                return cached
        value = artifact.for_layout(layout)
        with self._guard:
            existing = self._layouts.get(key)
            if existing is not None:
                return existing
            self._layouts[key] = value
            self._layouts.move_to_end(key)
            if len(self._layouts) > 32:
                self._layouts.popitem(last=False)
            return value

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
        layout_artifact = self.layout_artifact(artifact, layout)
        candidates = None
        if bbox is not None:
            candidates = self._index_for(artifact, layout, layout_artifact).query(
                bbox, layout=layout
            )
            self.metrics.incr("spatial_candidates", len(candidates))
        filtered = layout_artifact.filter_bbox(bbox, limit, min_span, candidates=candidates)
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
        candidate = DwgSceneSpatialIndex(layout_artifact or self.layout_artifact(artifact, layout))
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

    def _digest_for(self, source: Path, stat: os.stat_result) -> str:
        key = (str(source.resolve()), stat.st_size, stat.st_mtime_ns)
        with self._guard:
            cached = self._sha_cache.get(key)
            if cached is not None:
                self._sha_cache.move_to_end(key)
                return cached
        digest = self._hasher.compute_hash(str(source))
        with self._guard:
            self._sha_cache[key] = digest
            self._sha_cache.move_to_end(key)
            while len(self._sha_cache) > 256:
                self._sha_cache.popitem(last=False)
        return digest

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
        digest = self._digest_for(source, stat)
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
                raise DwgSceneError(f"DWG scene extraction failed: {exc}") from exc
            if artifact.file_sha256 != digest:
                raise DwgSceneError("scene SHA does not match source")
            artifact = self._enrich(artifact)
            self._cache.put(artifact)
            self._remember(artifact)
            return artifact

    @staticmethod
    def _artifact_weight(artifact: DwgSceneArtifact) -> int:
        weight = 1024
        for entity in artifact.entities:
            weight += 256
            geometry = entity.geometry
            weight += len(geometry.points) * 16
            for field in (entity.fill_loops, entity.hatch_loops, entity.text_paths):
                if field:
                    weight += sum(len(loop) for loop in field) * 16
            if geometry.text:
                weight += len(geometry.text) * 2
        return weight

    def _remember(self, artifact: DwgSceneArtifact) -> None:
        weight = self._artifact_weight(artifact)
        if weight > self._MAX_ARTIFACT_BYTES:
            self.metrics.incr("artifact_memory_rejected")
            with self._guard:
                self._artifacts.pop(artifact.file_sha256, None)
                self._artifact_bytes -= self._artifact_weights.pop(artifact.file_sha256, 0)
            return
        with self._guard:
            old = self._artifacts.pop(artifact.file_sha256, None)
            if old is not None:
                self._artifact_bytes -= self._artifact_weights.pop(artifact.file_sha256, 0)
            self._artifacts[artifact.file_sha256] = artifact
            self._artifact_weights[artifact.file_sha256] = weight
            self._artifact_bytes += weight
            while len(self._artifacts) > self._MAX_ARTIFACTS or (
                self._artifact_bytes > self._MAX_ARTIFACT_BYTES and len(self._artifacts) > 1
            ):
                removed, _ = self._artifacts.popitem(last=False)
                for key in [key for key in self._layouts if key[0] == removed]:
                    self._layouts.pop(key, None)
                for key in [key for key in self._indexes if key[0] == removed]:
                    self._indexes.pop(key, None)
                for key in [key for key in self._layout_scenes if key[0] == removed]:
                    self._layout_scenes.pop(key, None)
                    self._layout_bytes -= self._layout_weights.pop(key, 0)
                self._artifact_bytes -= self._artifact_weights.pop(removed, 0)

    def _enrich(self, artifact: DwgSceneArtifact) -> DwgSceneArtifact:
        if self._text_renderer is None:
            return artifact
        started = time.perf_counter()
        enriched = self._text_renderer(artifact)
        self.metrics.observe("enrich_seconds", time.perf_counter() - started)
        self.metrics.incr("enriched_scenes")
        return enriched
