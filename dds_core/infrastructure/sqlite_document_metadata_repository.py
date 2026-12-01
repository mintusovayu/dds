"""SQLite-репозиторий обновления метаданных документов."""

from __future__ import annotations

from ..domain.interfaces import IDatabase


class SqliteDocumentMetadataRepository:
    def __init__(self, db: IDatabase) -> None:
        self._db = db

    def documents(self) -> list[tuple[str, str]]:
        return [
            (str(row[0]), str(row[1]))
            for row in self._db.execute("SELECT doc_id, file_path FROM documents")
        ]

    def has_pending_documents(self) -> bool:
        """Есть ли документы, которым ещё не заполнены фильтры."""
        rows = self._db.execute(
            "SELECT 1 FROM documents "
            "WHERE unmatched_flag = 0 AND ("
            "object_code IS NULL OR discipline_code IS NULL "
            "OR document_type_code IS NULL) LIMIT 1"
        )
        return bool(rows)

    def update_metadata(
        self,
        rows: list[tuple[str, str | None, str | None, str | None, int]],
    ) -> None:
        if not rows:
            return
        self._db.execute_write_many(
            [
                (
                    "UPDATE documents SET object_code = ?, discipline_code = ?, "
                    "document_type_code = ?, unmatched_flag = ? WHERE doc_id = ?",
                    (object_code, discipline_code, document_type, unmatched, doc_id),
                )
                for doc_id, object_code, discipline_code, document_type, unmatched in rows
            ]
        )
