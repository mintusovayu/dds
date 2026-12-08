"""Subprocess adapter for the read-only Rust scene command."""

from __future__ import annotations

from pathlib import Path

from ..domain.dwg import DwgExtractorError, DwgLimits
from ..domain.dwg_scene import DWG_SCENE_EXTRACTOR_VERSION, DwgSceneArtifact
from .dwg_scene_codec import scene_from_payload
from .sidecar_runner import SidecarRunner


class SubprocessDwgSceneExtractor:
    def __init__(self, binary_path: str) -> None:
        self._runner = SidecarRunner(binary_path)

    @property
    def extractor_version(self) -> int:
        return DWG_SCENE_EXTRACTOR_VERSION

    @property
    def binary_path(self) -> str:
        return self._runner.binary_path

    def extract(
        self, path: str, *, limits: DwgLimits, layout: str | None = None
    ) -> DwgSceneArtifact:
        if not Path(path).is_file():
            raise DwgExtractorError(f"DWG not found: {path}")
        payload = self._runner.run_json_file(
            [
                "--scene",
                "--input",
                path,
                "--max-entities",
                str(limits.max_entities),
                "--max-file-bytes",
                str(limits.max_file_bytes),
                *(["--layout", layout] if layout else []),
            ],
            timeout=limits.timeout_seconds,
            label="scene",
        )
        try:
            return scene_from_payload(payload)
        except (ValueError, TypeError) as exc:
            raise DwgExtractorError(f"DWG scene sidecar returned invalid JSON: {exc}") from exc
