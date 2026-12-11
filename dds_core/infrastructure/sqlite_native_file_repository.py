"""SQLite-репозиторий редактируемых копий PDF."""

from __future__ import annotations

from ..domain.editable_files import NativeFileRecord
from ..domain.interfaces import IDatabase


class SqliteNativeFileRepository:
    """Хранит одну лучшую native-копию на документ."""

    def __init__(self, db: IDatabase) -> None:
        self._db = db

    def replace_all(self, rows: list[tuple]) -> None:
        queries: list[tuple[str, tuple]] = [("DELETE FROM document_native_files", ())]
        queries.extend(
            (
                "INSERT INTO document_native_files "
                "(doc_id, file_path, extension, file_size, match_kind, "
                " confidence, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                row,
            )
            for row in rows
        )
        self._db.execute_write_many(queries)

    def for_doc(self, doc_id: str) -> NativeFileRecord | None:
        rows = self._db.execute(
            "SELECT doc_id, file_path, extension, file_size, match_kind, "
            "confidence FROM document_native_files WHERE doc_id = ?",
            (doc_id,),
        )
        return NativeFileRecord(*rows[0]) if rows else None

    def for_docs(self, doc_ids: list[str]) -> dict[str, NativeFileRecord]:
        if not doc_ids:
            return {}
        placeholders = ", ".join("?" for _ in doc_ids)
        rows = self._db.execute(
            "SELECT doc_id, file_path, extension, file_size, match_kind, "
            f"confidence FROM document_native_files WHERE doc_id IN ({placeholders})",
            tuple(doc_ids),
        )
        return {str(row[0]): NativeFileRecord(*row) for row in rows}
