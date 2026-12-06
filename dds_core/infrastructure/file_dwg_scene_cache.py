"""Content-addressed cache for read-only DWG viewer scenes."""

from __future__ import annotations

import gzip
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

    def _path(self, sha: str, layout: str = "") -> Path:
        if not _SHA_RE.fullmatch(sha):
            raise ValueError("invalid scene SHA")
        suffix = f"-{self._variant}" if self._variant else ""
        if layout:
            safe_layout = re.sub(r"[^A-Za-z0-9_.-]+", "_", layout)[:80]
            suffix += f"-layout-{safe_layout}"
        return self._root / sha[:2] / sha / f"scene-v{self._extractor_version}{suffix}.json"

    def _read(self, path: Path, file_sha256: str) -> DwgSceneArtifact | None:
        compressed = path.with_suffix(path.suffix + ".gz")
        try:
            if compressed.is_file():
                with gzip.open(compressed, "rt", encoding="utf-8") as stream:
                    payload = json.load(stream)
            else:
                payload = json.loads(path.read_text(encoding="utf-8"))
            artifact = scene_from_payload(payload)
        except (OSError, ValueError, json.JSONDecodeError):
            return None
        if artifact.file_sha256 != file_sha256:
            return None
        return artifact

    def get(self, file_sha256: str) -> DwgSceneArtifact | None:
        return self._read(self._path(file_sha256), file_sha256)

    def get_layout(self, file_sha256: str, layout: str) -> DwgSceneArtifact | None:
        return self._read(self._path(file_sha256, layout), file_sha256)

    def put_layout(self, artifact: DwgSceneArtifact, layout: str) -> None:
        self._write(artifact, self._path(artifact.file_sha256, layout))

    def prune(self, max_files: int = 2048, max_bytes: int | None = None) -> int:
        """Delete oldest scene files above count and optional byte budgets."""
        if max_files <= 0:
            raise ValueError("max_files must be positive")
        if max_bytes is not None and max_bytes <= 0:
            raise ValueError("max_bytes must be positive")
        paths = sorted(
            [
                *self._root.rglob(f"scene-v{self._extractor_version}*.json"),
                *self._root.rglob(f"scene-v{self._extractor_version}*.json.gz"),
            ],
            key=lambda path: path.stat().st_mtime,
        )
        total_bytes = sum(path.stat().st_size for path in paths)
        removed = 0
        while paths and (
            len(paths) > max_files
            or (max_bytes is not None and total_bytes > max_bytes)
        ):
            path = paths.pop(0)
            try:
                size = path.stat().st_size
                path.unlink()
                total_bytes -= size
                removed += 1
            except OSError:
                continue
        return removed

    def put(self, artifact: DwgSceneArtifact) -> None:
        self._write(artifact, self._path(artifact.file_sha256))

    def _write(self, artifact: DwgSceneArtifact, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        body = json.dumps(
            scene_to_payload(artifact),
            ensure_ascii=False,
            separators=(",", ":"),
        )
        target = path
        compressed = path.with_suffix(path.suffix + ".gz")
        fd, temporary = tempfile.mkstemp(prefix=".scene-", suffix=".tmp", dir=path.parent)
        try:
            if len(body.encode("utf-8")) > 8 * 1024 * 1024:
                target = compressed
                with os.fdopen(fd, "wb") as stream:
                    with gzip.GzipFile(fileobj=stream, mode="wb", mtime=0) as gz:
                        gz.write(body.encode("utf-8"))
                    stream.flush()
                    os.fsync(stream.fileno())
            else:
                with os.fdopen(fd, "w", encoding="utf-8") as stream:
                    stream.write(body)
                    stream.flush()
                    os.fsync(stream.fileno())
            os.replace(temporary, target)
            other = path if target == compressed else compressed
            try:
                other.unlink()
            except OSError:
                pass
        except BaseException:
            try:
                os.unlink(temporary)
            except OSError:
                pass
            raise
