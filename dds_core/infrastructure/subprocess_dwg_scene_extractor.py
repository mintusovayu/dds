"""Subprocess adapter for the read-only Rust scene command."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from ..domain.dwg import DwgExtractorError, DwgLimits
from ..domain.dwg_scene import DWG_SCENE_EXTRACTOR_VERSION, DwgSceneArtifact
from .dwg_scene_codec import scene_from_payload


class SubprocessDwgSceneExtractor:
    def __init__(self, binary_path: str) -> None:
        candidate = Path(binary_path).expanduser()
        self._binary_path = str(candidate) if candidate.is_file() else ""
        if not self._binary_path:
            found = shutil.which(binary_path)
            if not found:
                raise ValueError(f"DWG sidecar not found: {binary_path}")
            self._binary_path = found

    @property
    def extractor_version(self) -> int:
        return DWG_SCENE_EXTRACTOR_VERSION

    @property
    def binary_path(self) -> str:
        return self._binary_path

    def extract(self, path: str, *, limits: DwgLimits) -> DwgSceneArtifact:
        if not Path(path).is_file():
            raise DwgExtractorError(f"DWG not found: {path}")
        command = [
            self._binary_path,
            "--scene",
            "--input",
            path,
            "--max-entities",
            str(limits.max_entities),
        ]
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=limits.timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise DwgExtractorError("DWG scene extraction timed out") from exc
        except OSError as exc:
            raise DwgExtractorError(f"DWG scene sidecar cannot start: {exc}") from exc
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "").strip()[-500:]
            raise DwgExtractorError(f"DWG scene sidecar exited {completed.returncode}: {detail}")
        try:
            return scene_from_payload(json.loads(completed.stdout))
        except (json.JSONDecodeError, ValueError) as exc:
            raise DwgExtractorError(f"DWG scene sidecar returned invalid JSON: {exc}") from exc
