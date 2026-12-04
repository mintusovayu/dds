"""Atomic filesystem cache for DWG artifacts.

Layout::

    <root>/<first-two-sha>/<sha>/v1.json

The cache is content-addressed by source SHA and never derives a path from a
DWG filename. Symlinks and traversal are therefore out of scope.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path

from ..domain.dwg import DWG_EXTRACTOR_VERSION, DwgArtifact
from .dwg_artifact_codec import artifact_from_payload, artifact_to_payload

_SHA_RE = re.compile(r"^[0-9a-f]{64}$")


class FileDwgArtifactCache:
    """Persistent cache implementing ``IDwgArtifactCache``."""

    def __init__(self, root: str | Path, extractor_version: int = DWG_EXTRACTOR_VERSION) -> None:
        if extractor_version <= 0:
            raise ValueError("extractor_version must be positive")
        self._root = Path(root).expanduser()
        self._extractor_version = extractor_version

    @property
    def extractor_version(self) -> int:
        return self._extractor_version

    @property
    def root(self) -> Path:
        return self._root

    def _path(self, file_sha256: str) -> Path:
        if not _SHA_RE.fullmatch(file_sha256):
            raise ValueError("file_sha256 must be 64 lowercase hex characters")
        return self._root / file_sha256[:2] / file_sha256 / f"v{self._extractor_version}.json"

    def get(self, file_sha256: str) -> DwgArtifact | None:
        path = self._path(file_sha256)
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            artifact = artifact_from_payload(payload)
        except (OSError, ValueError, json.JSONDecodeError):
            # Missing/corrupt cache is a miss, not a source failure.
            return None
        if artifact.extractor_version != self._extractor_version:
            return None
        if artifact.file.sha256 != file_sha256:
            return None
        return artifact

    def put(self, artifact: DwgArtifact) -> None:
        path = self._path(artifact.file.sha256)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = artifact_to_payload(artifact)
        fd, temporary = tempfile.mkstemp(prefix=".artifact-", suffix=".tmp", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(payload, stream, ensure_ascii=False, separators=(",", ":"))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except BaseException:
            try:
                os.unlink(temporary)
            except OSError:
                pass
            raise
