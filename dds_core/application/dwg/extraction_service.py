"""Application service for cached, validated DWG extraction."""

from __future__ import annotations

import threading
import weakref
from pathlib import Path

from ...domain.dwg import (
    DWG_EXTRACTOR_VERSION,
    DwgArtifact,
    DwgContractError,
    DwgExtractorError,
    DwgLimits,
    IDwgArtifactCache,
    IDwgExtractor,
)
from ...domain.scanning import IHasher


class DwgExtractionError(RuntimeError):
    """Base error for the DWG extraction use case."""


class DwgFileTooLargeError(DwgExtractionError):
    """Source file exceeds the configured resource limit."""


class DwgArtifactInvalidError(DwgExtractionError):
    """An extractor or cache returned an invalid artifact."""


class DwgExtractionService:
    """Return a cached artifact or run the sidecar exactly once per SHA.

    The service owns policy (size limits, cache, SHA consistency); the adapter
    owns process invocation and JSON mapping. A per-SHA lock prevents duplicate
    extraction when several scan workers meet the same native file.
    """

    def __init__(
        self,
        extractor: IDwgExtractor,
        cache: IDwgArtifactCache,
        hasher: IHasher,
        limits: DwgLimits,
    ) -> None:
        if extractor.extractor_version != DWG_EXTRACTOR_VERSION:
            raise ValueError("extractor_version does not match the DWG contract")
        if cache.extractor_version != DWG_EXTRACTOR_VERSION:
            raise ValueError("cache extractor_version does not match the DWG contract")
        self._extractor = extractor
        self._cache = cache
        self._hasher = hasher
        self._limits = limits
        self._guard = threading.Lock()
        self._locks: weakref.WeakValueDictionary[str, threading.Lock] = (
            weakref.WeakValueDictionary()
        )

    @property
    def limits(self) -> DwgLimits:
        """Immutable resource limits used by this service."""
        return self._limits

    def extract(self, path: str) -> DwgArtifact:
        """Extract ``path`` or return a cache hit.

        The source SHA is computed before the cache lookup. A cache entry is
        only accepted when it describes the same SHA and size; otherwise a new
        extraction replaces it.
        """
        source = Path(path)
        try:
            is_file = source.is_file()
        except OSError as exc:
            raise DwgExtractionError(f"cannot stat DWG: {path}") from exc
        if not is_file:
            raise DwgExtractionError(f"DWG not found: {path}")
        try:
            size = source.stat().st_size
        except OSError as exc:
            raise DwgExtractionError(f"cannot stat DWG: {path}") from exc
        if size > self._limits.max_file_bytes:
            raise DwgFileTooLargeError(
                f"DWG size {size} exceeds max_file_bytes={self._limits.max_file_bytes}"
            )
        try:
            file_sha = self._hasher.compute_hash(str(source))
        except OSError as exc:
            raise DwgExtractionError(f"cannot hash DWG: {path}") from exc
        if len(file_sha) != 64:
            raise DwgArtifactInvalidError("hasher returned a non-SHA256 value")

        with self._guard:
            lock = self._locks.get(file_sha)
            if lock is None:
                lock = threading.Lock()
                self._locks[file_sha] = lock
        with lock:
            try:
                cached = self._cache.get(file_sha)
            except OSError as exc:
                raise DwgArtifactInvalidError("cannot read DWG cache") from exc
            if cached is not None:
                self._validate(cached, file_sha, size)
                return cached
            try:
                artifact = self._extractor.extract(str(source), limits=self._limits)
            except DwgExtractorError as exc:
                raise DwgExtractionError(str(exc)) from exc
            self._validate(artifact, file_sha, size)
            try:
                self._cache.put(artifact)
            except OSError as exc:
                raise DwgArtifactInvalidError("cannot write DWG cache") from exc
            return artifact

    @staticmethod
    def _validate(artifact: DwgArtifact, file_sha: str, size: int) -> None:
        try:
            if artifact.file.sha256 != file_sha:
                raise DwgContractError("artifact SHA-256 does not match source")
            if artifact.file.size_bytes != size:
                raise DwgContractError("artifact size does not match source")
            if not artifact.file.path:
                raise DwgContractError("artifact file path is empty")
        except DwgContractError as exc:
            raise DwgArtifactInvalidError(str(exc)) from exc
