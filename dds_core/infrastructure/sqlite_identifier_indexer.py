"""Полная перестройка индекса идентификаторов из page_text."""

from __future__ import annotations

import time

from ..application.identifier_extraction import extract_identifiers
from ..domain.interfaces import IDatabase


class SqliteIdentifierIndexer:
    """Строит `document_identifiers`/`identifier_fts` из page_text."""

    def __init__(self, db: IDatabase, batch_size: int = 500) -> None:
        self._db = db
        self._batch_size = max(1, batch_size)

    def rebuild(self) -> int:
        """Очищает и заново строит индекс; возвращает число записей."""
        self._db.execute_write("DELETE FROM identifier_fts")
        self._db.execute_write("DELETE FROM document_identifiers")
        rows = self._db.execute(
            "SELECT doc_id, page_number, text_content "
            "FROM page_text ORDER BY rowid"
        )
        batch: list[tuple] = []
        total = 0
        started = time.monotonic()
        for doc_id, page_number, text in rows:
            seen: set[str] = set()
            for candidate in extract_identifiers(str(text)):
                if candidate.skeleton in seen:
                    continue
                seen.add(candidate.skeleton)
                batch.append(
                    (
                        str(doc_id),
                        int(page_number),
                        candidate.start,
                        candidate.end,
                        candidate.original,
                        candidate.skeleton,
                        candidate.features,
                    )
                )
            if len(batch) >= self._batch_size:
                self._flush(batch)
                total += len(batch)
                batch.clear()
        if batch:
            self._flush(batch)
            total += len(batch)
        self._db.execute_write(
            "INSERT INTO identifier_fts "
            "(rowid, skeleton, identifier_id, doc_id, page_number) "
            "SELECT identifier_id, skeleton, identifier_id, doc_id, page_number "
            "FROM document_identifiers"
        )
        _ = time.monotonic() - started
        return total

    def _flush(self, batch: list[tuple]) -> None:
        self._db.execute_write_many(
            [
                (
                    "INSERT OR IGNORE INTO document_identifiers "
                    "(doc_id, page_number, start_offset, end_offset, "
                    " original, skeleton, features) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    item,
                )
                for item in batch
            ]
        )
