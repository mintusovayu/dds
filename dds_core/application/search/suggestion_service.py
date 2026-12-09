"""Search suggestions assembled from read-side document data."""

from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict
from dataclasses import replace

from ...domain.search import (
    IQueryPopularityRepository,
    ISearchSuggestionRepository,
    ISuggestionTermRepository,
    ITagSuggestionRepository,
    SearchSuggestion,
)


class SearchSuggestionService:
    """Prefix suggestions for document titles and file names.

    The repository is read-only. The service owns a small per-worker
    LRU+TTL cache so repeated keystrokes for the same prefix do not hit
    SQLite again.
    """

    def __init__(
        self,
        repository: ISearchSuggestionRepository,
        *,
        term_repository: ISuggestionTermRepository | None = None,
        popularity_repository: IQueryPopularityRepository | None = None,
        tag_repository: ITagSuggestionRepository | None = None,
        cache_size: int = 512,
        cache_ttl_seconds: float = 30.0,
    ) -> None:
        self._repository = repository
        self._term_repository = term_repository
        self._popularity_repository = popularity_repository
        self._tag_repository = tag_repository
        self._max_entries = max(1, cache_size)
        self._ttl = max(0.0, cache_ttl_seconds)
        self._lock = threading.Lock()
        self._cache: OrderedDict[
            tuple[str, str | None, str | None, str | None, int, str],
            tuple[float, tuple[SearchSuggestion, ...]],
        ] = OrderedDict()
        self._stats = {
            "requests": 0,
            "cache_hits": 0,
            "documents": 0,
            "terms": 0,
            "popular": 0,
            "tags": 0,
        }
        self._stats_lock = threading.Lock()

    def suggest(
        self,
        prefix: str,
        *,
        object_code: str | None = None,
        discipline_code: str | None = None,
        document_type_code: str | None = None,
        limit: int = 8,
        profile: str = "balanced",
    ) -> list[SearchSuggestion]:
        """Returns ranked document suggestions for ``prefix``."""
        normalized = " ".join((prefix or "").split())
        if len(normalized) < 2:
            return []
        limit = max(1, min(int(limit), 20))
        key = (
            normalized.casefold(),
            object_code,
            discipline_code,
            document_type_code,
            limit,
            profile,
        )
        with self._stats_lock:
            self._stats["requests"] += 1
        cached = self._get_cached(key)
        if cached is not None:
            with self._stats_lock:
                self._stats["cache_hits"] += 1
            return list(cached)

        items = self._repository.suggest_documents(
            normalized,
            object_code=object_code,
            discipline_code=discipline_code,
            document_type_code=document_type_code,
            limit=limit * 2,
        )
        if self._term_repository is not None:
            items.extend(
                self._term_repository.suggest_terms(
                    normalized,
                    limit,
                    object_code=object_code,
                    discipline_code=discipline_code,
                    document_type_code=document_type_code,
                )
            )
        if self._tag_repository is not None:
            tag_limit = max(1, min(3, limit // 3))
            items.extend(self._tag_repository.suggest_tags(normalized, tag_limit))
        if self._popularity_repository is not None:
            items.extend(self._popularity_repository.suggest_popular(normalized, limit))
        ranked = self._rank(normalized, items, limit, profile)
        with self._stats_lock:
            for item in ranked:
                counter = {
                    "document": "documents",
                    "term": "terms",
                    "popular": "popular",
                    "tag": "tags",
                }.get(item.kind)
                if counter:
                    self._stats[counter] += 1
        if not any(item.kind == "term" for item in ranked):
            term_items = [item for item in items if item.kind == "term"]
            if term_items and limit >= 2:
                best_term = self._rank(normalized, term_items, 1, profile)[0]
                ranked = (*ranked[: limit - 1], best_term)
        if not any(item.kind == "tag" for item in ranked):
            tag_items = [item for item in items if item.kind == "tag"]
            if tag_items and limit >= 2:
                best_tag = self._rank(normalized, tag_items, 1, profile)[0]
                ranked = (*ranked[: limit - 1], best_tag)
        if not any(item.kind == "popular" for item in ranked):
            popular_items = [item for item in items if item.kind == "popular"]
            if popular_items and limit >= 2:
                best_popular = self._rank(normalized, popular_items, 1, profile)[0]
                ranked = (*ranked[: limit - 1], best_popular)
        self._put_cached(key, ranked)
        return list(ranked)

    def record_query(self, query: str) -> None:
        """Records a successful query for anonymous popularity."""
        if self._popularity_repository is not None:
            self._popularity_repository.record_query(query)

    def stats(self) -> dict[str, int]:
        """Returns per-worker suggestion counters."""
        with self._stats_lock:
            return dict(self._stats)

    def invalidate(self) -> None:
        """Drops all cached suggestions (e.g. after a scan)."""
        with self._lock:
            self._cache.clear()

    def rebuild_terms(self) -> int:
        """Rebuilds the term dictionary and clears the cache."""
        if self._term_repository is None:
            return 0
        count = self._term_repository.rebuild_terms()
        self.invalidate()
        return count

    def rebuild_context(self) -> int:
        """Rebuilds filter-scoped context terms after secondary scan."""
        if self._term_repository is None:
            return 0
        count = self._term_repository.rebuild_context()
        self.invalidate()
        return count

    @staticmethod
    def _rank(
        prefix: str,
        items: list[SearchSuggestion],
        limit: int,
        profile: str = "balanced",
    ) -> tuple[SearchSuggestion, ...]:
        multipliers = {
            "balanced": {"document": 1.0, "term": 1.0, "popular": 1.0},
            "terms": {"document": 0.85, "term": 1.3, "popular": 0.75},
            "popular": {"document": 0.9, "term": 0.8, "popular": 1.35, "tag": 1.0},
        }.get(profile, {"document": 1.0, "term": 1.0, "popular": 1.0, "tag": 1.05})
        needle = prefix.casefold()
        seen: set[str] = set()
        scored: list[SearchSuggestion] = []
        for item in items:
            if item.doc_id in seen:
                continue
            seen.add(item.doc_id)
            text = (item.text or "").strip()
            if not text:
                continue
            lowered = text.casefold()
            if lowered == needle:
                quality = 1.0
            elif lowered.startswith(needle):
                quality = 0.8
            elif needle in lowered:
                quality = 0.45
            else:
                quality = 0.2
            if item.kind == "tag":
                score = 0.82 + quality * 0.25
            elif item.kind == "term":
                frequency_bonus = min(
                    0.25, math.log10(max(1.0, item.score) + 1.0) / 12.0
                )
                score = 0.45 + quality * 0.35 + frequency_bonus
                score += min(0.15, 0.15 / max(1, len(text)))
            elif item.kind == "popular":
                frequency_bonus = min(
                    0.25, math.log10(max(1.0, item.score) + 1.0) / 12.0
                )
                score = 0.55 + quality * 0.3 + frequency_bonus
            else:
                score = quality + min(0.15, 0.15 / max(1, len(text)))
            score *= multipliers.get(item.kind, 1.0)
            scored.append(replace(item, score=round(score, 4)))
        scored.sort(key=lambda item: (-item.score, len(item.text), item.text.casefold()))
        return tuple(scored[:limit])

    def _get_cached(
        self,
        key: tuple[str, str | None, str | None, str | None, int, str],
    ) -> tuple[SearchSuggestion, ...] | None:
        with self._lock:
            item = self._cache.get(key)
            if item is None:
                return None
            ts, value = item
            if self._ttl and time.monotonic() - ts > self._ttl:
                self._cache.pop(key, None)
                return None
            self._cache.move_to_end(key)
            return value

    def _put_cached(
        self,
        key: tuple[str, str | None, str | None, str | None, int, str],
        value: tuple[SearchSuggestion, ...],
    ) -> None:
        with self._lock:
            self._cache[key] = (time.monotonic(), value)
            self._cache.move_to_end(key)
            while len(self._cache) > self._max_entries:
                self._cache.popitem(last=False)
