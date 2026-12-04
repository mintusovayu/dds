"""Application service exposing DWG effective text through SearchResult."""

from __future__ import annotations

from ..domain.dwg_text import IDwgTextIndexRepository
from ..domain.models import PageHit, SearchResult
from ..domain.repositories import IDocumentRepository
from .snippet_builder import build_snippet


class DwgTextSearchService:
    """Group FTS5 DWG hits by document for the main search response."""

    def __init__(
        self,
        repository: IDwgTextIndexRepository,
        document_repository: IDocumentRepository,
    ) -> None:
        self._repository = repository
        self._document_repository = document_repository

    def search(self, query: str, limit: int, offset: int = 0) -> list[SearchResult]:
        if limit <= 0 or offset < 0:
            raise ValueError("invalid search window")
        rows = self._repository.search(query, limit=max(limit * 4, limit + offset))
        grouped: dict[str, list[dict]] = {}
        for row in rows:
            grouped.setdefault(str(row["doc_id"]), []).append(row)
        results: list[SearchResult] = []
        for doc_id, hits in list(grouped.items())[offset : offset + limit]:
            document = self._document_repository.get_by_id(doc_id)
            if document is None:
                continue
            pages = []
            ranks = []
            for hit in hits:
                snippet, terms = build_snippet(str(hit.get("clean_text") or ""), query)
                pages.append(
                    PageHit(
                        page_number=0,
                        snippet=snippet,
                        terms=terms,
                        source="dwg",
                        layout=str(hit.get("layout") or ""),
                        handle=str(hit.get("handle") or ""),
                    )
                )
                ranks.append(float(hit.get("rank") or 0.0))
            results.append(
                SearchResult(
                    doc_id=doc_id,
                    file_path=document.file_path,
                    pages=pages,
                    pages_total=len(pages),
                    relevance_score=min(ranks) if ranks else 0.0,
                    last_modified=document.last_modified,
                )
            )
        return results
