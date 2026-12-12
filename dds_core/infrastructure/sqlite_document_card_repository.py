"""SQLite read-side репозиторий карточки документа."""

from __future__ import annotations

from typing import Any

from ..domain.document_card_records import (
    BaseRelationRecord,
    FamilyDocumentRecord,
    FamilyMemberRecord,
    SetAllMemberRecord,
    SetGenIdentifierRecord,
    SetMemberRecord,
    TqrFamilyRecord,
    TqrRelationRecord,
)
from ..domain.editable_files import NativeFileRecord
from ..domain.interfaces import IDatabase


def _set_prefix_bounds(set_prefix: str) -> tuple[str, str]:
    """Возвращает диапазон ключей для префикса комплекта.

    ``family_key LIKE 'prefix-%'`` не использует уникальный BINARY-индекс
    family_key (LIKE по умолчанию регистронезависимый), из-за чего
    SQLite сканирует всю ``document_family_members``. Диапазон
    ``prefix-`` … ``prefix.`` эквивалентен и использует индекс.
    """
    return f"{set_prefix}-", f"{set_prefix}."


class SqliteDocumentCardRepository:
    def __init__(self, db: IDatabase) -> None:
        self._db = db

    def document(self, doc_id: str) -> dict[str, Any] | None:
        rows = self._db.execute(
            "SELECT doc_id, file_path, file_hash, file_size, page_count, indexed_at "
            "FROM documents WHERE doc_id = ?",
            (doc_id,),
        )
        if not rows:
            return None
        row = rows[0]
        return {
            "doc_id": row[0],
            "file_path": row[1],
            "file_hash": row[2],
            "file_size": row[3],
            "page_count": row[4],
            "indexed_at": row[5],
        }

    def is_indexing(self) -> bool:
        rows = self._db.execute("SELECT status FROM scan_state ORDER BY scan_id DESC LIMIT 1")
        return bool(rows and str(rows[0][0]) == "running")

    def member(self, doc_id: str) -> FamilyMemberRecord | None:
        rows = self._db.execute(
            "SELECT family_id, role, official_revision, construction_kind, "
            "construction_number, construction_revision "
            "FROM document_family_members WHERE doc_id = ?",
            (doc_id,),
        )
        return FamilyMemberRecord(*rows[0]) if rows else None

    def family_key(self, family_id: str) -> str | None:
        rows = self._db.execute(
            "SELECT family_key FROM document_families WHERE family_id = ?",
            (family_id,),
        )
        return str(rows[0][0]) if rows else None

    def members(self, family_id: str) -> list[FamilyDocumentRecord]:
        return [
            FamilyDocumentRecord(*row)
            for row in self._db.execute(
                "SELECT m.doc_id, m.role, m.official_revision, d.file_path, "
                "d.file_hash, d.file_size, d.page_count "
                "FROM document_family_members m JOIN documents d ON d.doc_id=m.doc_id "
                "WHERE m.family_id = ? ORDER BY m.role, m.official_revision",
                (family_id,),
            )
        ]

    def tags_for_doc(self, doc_id: str) -> list[str]:
        """Returns canonical tags evidenced on a document."""
        rows = self._db.execute(
            "SELECT DISTINCT tag FROM tag_evidence "
            "WHERE doc_id = ? AND tag <> '' ORDER BY length(tag), tag LIMIT 200",
            (doc_id,),
        )
        return [str(row[0]) for row in rows]

    def set_members(self, set_prefix: str) -> list[SetMemberRecord]:
        """Официальные документы комплекта по префиксу family_key."""
        rows = self._db.execute(
            "SELECT f.family_key, m.doc_id, m.official_revision, "
            "d.file_path, d.file_hash, d.file_size, d.page_count "
            "FROM document_families f "
            "JOIN document_family_members m ON m.family_id = f.family_id "
            "JOIN documents d ON d.doc_id = m.doc_id "
            "WHERE f.family_key >= ? AND f.family_key < ? "
            "AND m.role = 'official' "
            "ORDER BY f.family_key, m.official_revision",
            _set_prefix_bounds(set_prefix),
        )
        return [SetMemberRecord(*row) for row in rows]

    def set_all_members(self, set_prefix: str) -> list[SetAllMemberRecord]:
        """Все роли документов комплекта для экспорта."""
        rows = self._db.execute(
            "SELECT f.family_key, m.doc_id, m.role, m.official_revision, "
            "m.construction_kind, m.construction_number, "
            "d.file_path, d.file_size, d.page_count "
            "FROM document_families f "
            "JOIN document_family_members m ON m.family_id = f.family_id "
            "JOIN documents d ON d.doc_id = m.doc_id "
            "WHERE f.family_key >= ? AND f.family_key < ? "
            "ORDER BY f.family_key, m.role, m.official_revision",
            _set_prefix_bounds(set_prefix),
        )
        return [SetAllMemberRecord(*row) for row in rows]

    def set_gen_identifiers(self, set_prefix: str) -> list[SetGenIdentifierRecord]:
        """Идентификаторы из GEN-документов комплекта для перечня."""
        rows = self._db.execute(
            "SELECT f.family_key, d.doc_id, i.page_number, i.original "
            "FROM document_families f "
            "JOIN document_family_members m ON m.family_id = f.family_id "
            "JOIN documents d ON d.doc_id = m.doc_id "
            "JOIN document_identifiers i ON i.doc_id = d.doc_id "
            "WHERE f.family_key >= ? AND f.family_key < ? "
            "AND m.role = 'official' "
            "AND f.document_type = 'GEN' "
            "ORDER BY f.family_key, i.page_number, i.start_offset",
            _set_prefix_bounds(set_prefix),
        )
        return [SetGenIdentifierRecord(*row) for row in rows]

    def tqr_relations(self, doc_id: str) -> list[TqrRelationRecord]:
        return [
            TqrRelationRecord(*row)
            for row in self._db.execute(
                "SELECT r.target_doc_id, r.target_family_id, r.raw_target_code, "
                "r.source, r.confidence, r.review_status, f.family_key, "
                "target.file_path "
                "FROM document_relations r "
                "LEFT JOIN document_families f ON f.family_id=r.target_family_id "
                "LEFT JOIN documents target ON target.doc_id=r.target_doc_id "
                "WHERE r.source_doc_id = ? AND r.relation_type='tqr_affects'",
                (doc_id,),
            )
        ]

    def base_relation(self, doc_id: str) -> BaseRelationRecord | None:
        rows = self._db.execute(
            "SELECT r.target_family_id, r.target_doc_id, f.family_key, "
            "target.file_path "
            "FROM document_relations r "
            "LEFT JOIN document_families f ON f.family_id=r.target_family_id "
            "LEFT JOIN documents target ON target.doc_id=r.target_doc_id "
            "WHERE r.source_doc_id = ? "
            "AND r.relation_type IN ('as_base','fd_base') LIMIT 1",
            (doc_id,),
        )
        return BaseRelationRecord(*rows[0]) if rows else None

    def native_for_docs(self, doc_ids: list[str]) -> dict[str, NativeFileRecord]:
        if not doc_ids:
            return {}
        placeholders = ", ".join("?" for _ in doc_ids)
        rows = self._db.execute(
            "SELECT doc_id, file_path, extension, file_size, match_kind, "
            f"confidence FROM document_native_files WHERE doc_id IN ({placeholders})",
            tuple(doc_ids),
        )
        return {str(row[0]): NativeFileRecord(*row) for row in rows}

    def search_flags(self, doc_ids: list[str]) -> dict[str, tuple[bool, bool, bool]]:
        """Возвращает флаги (TQR, AS, FD) для результатов поиска.

        Флаги вычисляются тремя множествами вместо коррелированных
        подзапросов на каждый документ: это даёт фиксированное число
        индексных запросов на всю страницу результатов.
        """
        if not doc_ids:
            return {}
        unique_ids = list(dict.fromkeys(str(doc_id) for doc_id in doc_ids))
        placeholders = ", ".join("?" for _ in unique_ids)
        family_rows = self._db.execute(
            "SELECT doc_id, family_id, role FROM document_family_members "
            f"WHERE doc_id IN ({placeholders})",
            tuple(unique_ids),
        )
        as_families = {str(row[1]) for row in family_rows if row[2] == "as" and row[1]}
        fd_docs = {str(row[0]) for row in family_rows if row[2] == "fd"}
        tqr_docs = {
            str(row[0])
            for row in self._db.execute(
                "SELECT DISTINCT target_doc_id FROM document_relations "
                "WHERE relation_type='tqr_affects' "
                f"AND target_doc_id IN ({placeholders})",
                tuple(unique_ids),
            )
            if row[0]
        }
        tqr_family_docs = {
            str(row[0])
            for row in self._db.execute(
                "SELECT DISTINCT m.doc_id FROM document_relations r "
                "JOIN document_family_members m "
                "ON m.family_id = r.target_family_id "
                "WHERE r.relation_type='tqr_affects' "
                f"AND m.doc_id IN ({placeholders})",
                tuple(unique_ids),
            )
            if row[0]
        }
        as_docs = {str(row[0]) for row in family_rows if row[1] and str(row[1]) in as_families}
        tqr_all = tqr_docs | tqr_family_docs
        return {
            doc_id: (
                doc_id in tqr_all,
                doc_id in as_docs,
                doc_id in fd_docs,
            )
            for doc_id in unique_ids
        }

    def tqr_for_family(self, family_id: str) -> list[TqrFamilyRecord]:
        return [
            TqrFamilyRecord(*row)
            for row in self._db.execute(
                "SELECT r.source_doc_id, MIN(r.raw_target_code), MIN(r.source), "
                "MIN(r.confidence), MIN(r.review_status), d.file_path "
                "FROM document_relations r JOIN documents d ON d.doc_id=r.source_doc_id "
                "WHERE r.target_family_id = ? AND r.relation_type='tqr_affects' "
                "GROUP BY r.source_doc_id",
                (family_id,),
            )
        ]
