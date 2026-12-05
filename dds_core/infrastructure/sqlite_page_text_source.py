"""Read page text from the DDS ``page_text`` read-model."""

from __future__ import annotations

from .sqlite_adapter import SQLiteAdapter


class SqlitePageTextSource:
    """Implement ``IStoredTextSource`` without leaking SQL to application."""

    def __init__(self, db: SQLiteAdapter) -> None:
        self._db = db

    def page_texts_for_doc(self, doc_id: str) -> tuple[str, ...]:
        rows = self._db.execute(
            "SELECT text_content FROM page_text WHERE doc_id = ? ORDER BY page_number",
            (doc_id,),
        )
        return tuple(str(row[0]) for row in rows)
