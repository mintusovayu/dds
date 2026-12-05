"""Application service for tag cards."""

from __future__ import annotations

import time
from typing import Any

try:  # Windows has no resource module; metric degrades to None.
    import resource
except ImportError:  # pragma: no cover - platform-specific
    resource = None  # type: ignore[assignment]

from ..domain.tags import ITagRepository, TagCard, TagSearchItem, normalize_tag


class TagLookupService:
    """Resolves a tag and exposes the tag evidence index."""

    def __init__(self, repository: ITagRepository) -> None:
        self._repository = repository
        self._last_refresh: dict[str, Any] = {}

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
        started = time.monotonic()
        rss_before = (
            int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
            if resource is not None
            else None
        )
        try:
            count = int(refresh()) if doc_ids is None else int(refresh(doc_ids))
            rss_after = (
                int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
                if resource is not None
                else None
            )
            self._last_refresh = {
                "status": "ok",
                "count": count,
                "duration_ms": round((time.monotonic() - started) * 1000, 2),
                "peak_rss_delta_kb": (
                    rss_after - rss_before if rss_after is not None and rss_before is not None else None
                ),
                "doc_ids": len(doc_ids) if doc_ids is not None else None,
            }
            return count
        except Exception as exc:
            self._last_refresh = {
                "status": "error",
                "error": str(exc),
                "duration_ms": round((time.monotonic() - started) * 1000, 2),
                "doc_ids": len(doc_ids) if doc_ids is not None else None,
            }
            raise

    def stats(self) -> dict[str, Any]:
        return {
            "tags": self._repository.count(),
            "last_refresh": dict(self._last_refresh),
        }

    def ensure_indexed(self) -> int:
        if self._repository.count() > 0:
            return self.refresh_incremental()
        return self._repository.rebuild()
