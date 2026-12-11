"""SQLite repository for role-aware editable files (one-to-many)."""

from __future__ import annotations

from ..domain.editable_files import ArchiveRecord, EditableFileRecord, NativeFileRecord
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

    def primary_for_doc(self, doc_id: str) -> NativeFileRecord | None:
        rows = self._db.execute(
            "SELECT doc_id, file_path, extension, file_size, match_kind, "
            "confidence FROM document_editable_files "
            "WHERE doc_id = ? AND is_primary = 1 LIMIT 1",
            (doc_id,),
        )
        return NativeFileRecord(*rows[0]) if rows else None

    def archive_for_doc(self, doc_id: str) -> ArchiveRecord | None:
        rows = self._db.execute(
            "SELECT file_path FROM document_editable_files "
            "WHERE doc_id = ? AND extension IN ('.zip', '.7z', '.rar') "
            "AND role IN ('archive', 'primary_native') ORDER BY is_primary DESC, id LIMIT 1",
            (doc_id,),
        )
        return ArchiveRecord(str(rows[0][0])) if rows else None

    def list_for_doc(self, doc_id: str) -> list[EditableFileRecord]:
        return self.list_for_docs([doc_id]).get(doc_id, [])

    def list_for_docs(self, doc_ids: list[str]) -> dict[str, list[EditableFileRecord]]:
        if not doc_ids:
            return {}
        placeholders = ", ".join("?" for _ in doc_ids)
        rows = self._db.execute(
            "SELECT id, doc_id, file_path, extension, role, variant, is_primary, "
            "file_size, match_kind, confidence, updated_at "
            f"FROM document_editable_files WHERE doc_id IN ({placeholders}) "
            "ORDER BY is_primary DESC, id",
            tuple(doc_ids),
        )
        result: dict[str, list[EditableFileRecord]] = {doc_id: [] for doc_id in doc_ids}
        for row in rows:
            item: EditableFileRecord = {
                "id": int(row[0]),
                "doc_id": str(row[1]),
                "file_path": str(row[2]),
                "file_name": str(row[2]).replace("\\", "/").rsplit("/", 1)[-1],
                "extension": str(row[3]),
                "role": str(row[4]),
                "variant": str(row[5]),
                "is_primary": bool(row[6]),
                "file_size": int(row[7]),
                "match_kind": str(row[8]),
                "confidence": float(row[9]),
                "updated_at": str(row[10]),
            }
            result.setdefault(str(row[1]), []).append(item)
        return result

    def for_doc(self, doc_id: str) -> list[tuple]:
        return [
            tuple(row)
            for row in self._db.execute(
                "SELECT doc_id, file_path, extension, role, variant, is_primary "
                "FROM document_editable_files WHERE doc_id = ?",
                (doc_id,),
            )
        ]
