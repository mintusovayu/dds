"""SQLite repository for role-aware editable files (one-to-many)."""

from __future__ import annotations

from ..domain.interfaces import IDatabase


class SqliteEditableFileRepository:
    def __init__(self, db: IDatabase) -> None:
        self._db = db

    def replace_all(self, rows: list[tuple]) -> None:
        queries: list[tuple[str, tuple]] = [("DELETE FROM document_editable_files", ())]
        queries.extend(
            (
                "INSERT INTO document_editable_files "
                "(doc_id, file_path, extension, role, variant, is_primary, "
                " file_size, match_kind, confidence, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                row,
            )
            for row in rows
        )
        self._db.execute_write_many(queries)

    def primary_for_doc(self, doc_id: str) -> tuple | None:
        rows = self._db.execute(
            "SELECT doc_id, file_path, extension, file_size, match_kind, "
            "confidence FROM document_editable_files "
            "WHERE doc_id = ? AND is_primary = 1 LIMIT 1",
            (doc_id,),
        )
        return tuple(rows[0]) if rows else None

    def archive_for_doc(self, doc_id: str) -> tuple | None:
        rows = self._db.execute(
            "SELECT file_path FROM document_editable_files "
            "WHERE doc_id = ? AND extension IN ('.zip', '.7z', '.rar') "
            "AND role IN ('archive', 'primary_native') ORDER BY is_primary DESC, id LIMIT 1",
            (doc_id,),
        )
        return tuple(rows[0]) if rows else None

    def for_doc(self, doc_id: str) -> list[tuple]:
        return [
            tuple(row)
            for row in self._db.execute(
                "SELECT doc_id, file_path, extension, role, variant, is_primary "
                "FROM document_editable_files WHERE doc_id = ?",
                (doc_id,),
            )
        ]
