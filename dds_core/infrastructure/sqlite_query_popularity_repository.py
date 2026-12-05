"""Anonymous aggregate of successful search queries."""

from __future__ import annotations

from ..domain.search import SearchSuggestion
from .sqlite_adapter import SQLiteAdapter


class SqliteQueryPopularityRepository:
    """Stores query counters; never stores users or result rows."""

    def __init__(self, db: SQLiteAdapter) -> None:
        self._db = db

    def record_query(self, query: str) -> None:
        display = " ".join((query or "").split())
        if len(display) < 2 or len(display) > 100:
            return
        key = display.casefold()
        self._db.execute_write(
            "INSERT INTO query_popularity "
            "(query_key, display_query, hits, last_seen) "
            "VALUES (?, ?, 1, datetime('now')) "
            "ON CONFLICT(query_key) DO UPDATE SET "
            "hits = hits + 1, display_query = excluded.display_query, "
            "last_seen = datetime('now')",
            (key, display),
        )

    def suggest_popular(self, prefix: str, limit: int = 8) -> list[SearchSuggestion]:
        value = " ".join((prefix or "").split())
        if len(value) < 2:
            return []
        upper = value.casefold() + "\uffff"
        rows = self._db.execute(
            "SELECT display_query, hits FROM query_popularity "
            "WHERE query_key COLLATE NOCASE >= ? "
            "AND query_key COLLATE NOCASE < ? "
            "ORDER BY hits DESC, length(display_query), display_query "
            "LIMIT ?",
            (value.casefold(), upper, max(1, min(int(limit), 20))),
        )
        return [
            SearchSuggestion(
                doc_id="popular:" + str(query),
                text=str(query),
                hint="популярный запрос",
                score=float(hits or 0),
                kind="popular",
            )
            for query, hits in rows
        ]
