# Known-inactive DWG text subsystem; ask before deletion (see docs/dead-code-known-inactive.md).
"""Application service for persisting effective DWG text and correlation."""

from __future__ import annotations

from ..domain.dwg import DwgArtifact
from ..domain.dwg_text import DwgTextCorrelation, IDwgTextIndexRepository


class DwgTextIndexService:
    """Store one validated artifact/correlation pair for a DDS document."""

    def __init__(self, repository: IDwgTextIndexRepository) -> None:
        self._repository = repository

    def index(
        self,
        doc_id: str,
        artifact: DwgArtifact,
        correlation: DwgTextCorrelation,
    ) -> None:
        if not doc_id:
            raise ValueError("doc_id is empty")
        if artifact.file.path != correlation.dwg_path:
            raise ValueError("artifact and correlation refer to different DWG files")
        self._repository.replace_document(doc_id, artifact, correlation)

    def search(self, query: str, limit: int = 20) -> list[dict]:
        if limit <= 0:
            raise ValueError("limit must be positive")
        return self._repository.search(query, limit)
