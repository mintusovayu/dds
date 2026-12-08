"""Subprocess adapter for lightweight DWG layout/layer metadata."""

from __future__ import annotations

from pathlib import Path

from ..domain.dwg import DwgExtractorError, DwgLimits
from ..domain.dwg_artifacts import DwgMetaArtifact, validate_meta_payload
from .sidecar_runner import SidecarRunner


class SubprocessDwgMetaExtractor:
    def __init__(self, binary_path: str) -> None:
        self._runner = SidecarRunner(binary_path)
        self._cache: dict[tuple[str, int, int], DwgMetaArtifact] = {}

    @property
    def binary_path(self) -> str:
        return self._runner.binary_path

    def extract(self, path: str, *, limits: DwgLimits) -> DwgMetaArtifact:
        source = Path(path)
        if not source.is_file():
            raise DwgExtractorError(f"DWG not found: {path}")
        stat = source.stat()
        if stat.st_size > limits.max_file_bytes:
            raise DwgExtractorError("DWG exceeds viewer size limit")
        key = (str(source), stat.st_mtime_ns, stat.st_size)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        payload = self._runner.run_json_file(
            [
                "--meta",
                "--input",
                path,
                "--max-entities",
                str(limits.max_entities),
                "--max-file-bytes",
                str(limits.max_file_bytes),
            ],
            timeout=limits.timeout_seconds,
            label="meta",
        )
        try:
            validated = validate_meta_payload(payload)
        except ValueError as exc:
            raise DwgExtractorError(
                f"DWG meta sidecar returned an unsupported payload: {exc}"
            ) from exc
        if len(self._cache) > 32:
            self._cache.clear()
        self._cache[key] = validated
        return validated
