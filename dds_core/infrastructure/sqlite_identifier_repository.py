"""Чтение/поиск по индексу идентификаторов (ADR-013).

Таблица `document_identifiers` хранит оригинал и offsets; trigram-FTS
`identifier_fts` используется только для кандидатов при нечётком
поиске. Заполнение — `tools/build_identifier_index.py`.
"""

from __future__ import annotations

from ..application.identifier_extraction import skeletonize
from ..domain.interfaces import IDatabase
from ..domain.models import IdentifierHit


class SqliteIdentifierRepository:
    """Поиск идентификаторов по skeleton/trigram."""

    def __init__(self, db: IDatabase) -> None:
        self._db = db

    def count(self) -> int:
        rows = self._db.execute("SELECT count(*) FROM document_identifiers")
        return int(rows[0][0]) if rows else 0

    def search(self, query: str, limit: int = 50) -> list[IdentifierHit]:
        """Ищет идентификаторы, похожие на запрос.

        Сначала точное совпадение skeleton, затем trigram-кандидаты.
        """
        skeleton = skeletonize(query)
        if not skeleton:
            return []
        safe_limit = max(1, min(int(limit), 500))
        # Быстрый путь: точное совпадение skeleton (B-tree index).
        exact = self._db.execute(
            "SELECT doc_id, page_number, original, skeleton "
            "FROM document_identifiers WHERE skeleton = ? LIMIT ?",
            (skeleton, safe_limit),
        )
        if exact:
            return [
                IdentifierHit(
                    doc_id=str(row[0]),
                    page_number=int(row[1]),
                    original=str(row[2]),
                    skeleton=str(row[3]),
                    score=1.0,
                )
                for row in exact
            ]
        # Fallback: trigram-кандидаты для частичных/искажённых форм.
        match_query = '"' + skeleton.replace('"', '""') + '"'
        rows = self._db.execute(
            "SELECT i.doc_id, i.page_number, i.original, i.skeleton "
            "FROM identifier_fts f "
            "JOIN document_identifiers i ON i.identifier_id = f.rowid "
            "WHERE f.skeleton MATCH ? "
            "ORDER BY length(i.skeleton), i.identifier_id LIMIT ?",
            (match_query, safe_limit),
        )
        return [
            IdentifierHit(
                doc_id=str(row[0]),
                page_number=int(row[1]),
                original=str(row[2]),
                skeleton=str(row[3]),
                score=0.5,
            )
            for row in rows
        ]
