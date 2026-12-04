"""Content-addressed cache for read-only DWG viewer scenes."""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path

from ..domain.dwg_scene import DWG_SCENE_EXTRACTOR_VERSION, DwgSceneArtifact
from .dwg_scene_codec import scene_from_payload, scene_to_payload

_SHA_RE = re.compile(r"^[0-9a-f]{64}$")


class FileDwgSceneCache:
    def __init__(
        self,
        root: str | Path,
        extractor_version: int = DWG_SCENE_EXTRACTOR_VERSION,
        variant: str = "",
    ) -> None:
        if not re.fullmatch(r"[a-z0-9_-]{0,32}", variant):
            raise ValueError("invalid scene cache variant")
        self._root = Path(root).expanduser()
        self._extractor_version = extractor_version
        self._variant = variant

    @property
    def extractor_version(self) -> int:
        return self._extractor_version

    @property
    def root(self) -> Path:
        return self._root

    def _path(self, sha: str) -> Path:
        if not _SHA_RE.fullmatch(sha):
            raise ValueError("invalid scene SHA")
        suffix = f"-{self._variant}" if self._variant else ""
        return self._root / sha[:2] / sha / f"scene-v{self._extractor_version}{suffix}.json"

    def get(self, file_sha256: str) -> DwgSceneArtifact | None:
        path = self._path(file_sha256)
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            artifact = scene_from_payload(payload)
        except (OSError, ValueError, json.JSONDecodeError):
            return None
        if artifact.file_sha256 != file_sha256:
            return None
        return artifact

    def prune(self, max_files: int = 2048) -> int:
        """Delete oldest scene files above a count budget."""
        if max_files <= 0:
            raise ValueError("max_files must be positive")
        paths = sorted(
            self._root.rglob(f"scene-v{self._extractor_version}*.json"),
            key=lambda path: path.stat().st_mtime,
        )
        removed = 0
        for path in paths[: max(0, len(paths) - max_files)]:
            try:
                path.unlink()
                removed += 1
            except OSError:
                continue
        return removed

    def put(self, artifact: DwgSceneArtifact) -> None:
        path = self._path(artifact.file_sha256)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix=".scene-", suffix=".tmp", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(scene_to_payload(artifact), stream, ensure_ascii=False, separators=(",", ":"))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except BaseException:
            try:
                os.unlink(temporary)
            except OSError:
                pass
            raise
