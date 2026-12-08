# Known-inactive DWG text subsystem; ask before deletion (see docs/dead-code-known-inactive.md).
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
        results, _total = self.search_with_count(query, limit, offset)
        return results

    def search_with_count(
        self, query: str, limit: int, offset: int = 0
    ) -> tuple[list[SearchResult], int]:
        if limit <= 0 or offset < 0:
            raise ValueError("invalid search window")
        grouped = getattr(self._repository, "search_documents", None)
        if callable(grouped):
            documents, total = grouped(query, limit, offset)
        else:
            rows = self._repository.search(query, limit=max(limit * 4, limit + offset))
            buckets: dict[str, list[dict]] = {}
            for row in rows:
                buckets.setdefault(str(row["doc_id"]), []).append(row)
            documents = [
                {"doc_id": doc_id, "hits": hits}
                for doc_id, hits in list(buckets.items())[offset : offset + limit]
            ]
            total = len(documents) + offset
        results = [self._result(document, query) for document in documents]
        return [result for result in results if result is not None], total

    def document_ids(self, query: str) -> set[str]:
        """Return all DWG document ids for an exact merged total."""
        method = getattr(self._repository, "search_document_ids", None)
        if not callable(method):
            method = getattr(self._repository, "document_ids", None)
        if not callable(method):
            return set()
        return {str(doc_id) for doc_id in method(query)}

    def _result(self, document: dict, query: str) -> SearchResult | None:
        doc_id = str(document["doc_id"])
        document_meta = self._document_repository.get_by_id(doc_id)
        if document_meta is None:
            return None
        pages = []
        ranks = []
        for hit in document.get("hits") or []:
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
        return SearchResult(
            doc_id=doc_id,
            file_path=document_meta.file_path,
            pages=pages,
            pages_total=len(pages),
            relevance_score=min(ranks) if ranks else 0.0,
            last_modified=document_meta.last_modified,
        )
