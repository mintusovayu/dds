"""Application service for tag cards."""

from __future__ import annotations

from ..domain.tags import ITagRepository, TagCard, TagSearchItem, normalize_tag


class TagLookupService:
    """Resolves a tag and exposes the tag evidence index."""

    def __init__(self, repository: ITagRepository) -> None:
        self._repository = repository

    def get(self, tag: str) -> TagCard | None:
        normalized = normalize_tag(tag)
        if not normalized:
            return None
        return self._repository.get(normalized)

    def search_tags(
        self, query: str, limit: int = 50, offset: int = 0
    ) -> tuple[list[TagSearchItem], int]:
        search = getattr(self._repository, "search_tags", None)
        if search is None:
            return [], 0
        return search(query, limit=limit, offset=offset)

    def rebuild(self) -> int:
        return self._repository.rebuild()

    def refresh_incremental(self, doc_ids: set[str] | None = None) -> int:
        refresh = getattr(self._repository, "refresh_incremental", None)
        if refresh is None:
            return 0
        if doc_ids is None:
            return int(refresh())
        return int(refresh(doc_ids))

    def stats(self) -> dict[str, int]:
        return {"tags": self._repository.count()}

    def ensure_indexed(self) -> int:
        if self._repository.count() > 0:
            return self.refresh_incremental()
        return self._repository.rebuild()
