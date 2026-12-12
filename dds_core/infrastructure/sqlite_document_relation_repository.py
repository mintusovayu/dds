"""SQLite write/read repository relation-слоя."""

from __future__ import annotations

import pickle
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from typing import BinaryIO

from ..domain.document_card_records import (
    DocumentPathRecord,
    DocumentRelationRecord,
    OfficialFamilyDocRecord,
)
from ..domain.interfaces import IDatabase


class SqliteDocumentRelationRepository:
    def __init__(self, db: IDatabase) -> None:
        self._db = db
        self._batch: BinaryIO | None = None

    @contextmanager
    def write_batch(self) -> Iterator[None]:
        """Spools relation writes to disk and applies them atomically."""
        if self._batch is not None:
            yield
            return
        with tempfile.TemporaryFile() as spool:
            self._batch = spool
            try:
                yield
            except BaseException:
                self._batch = None
                raise
            self._batch = None
            spool.flush()
            spool.seek(0)

            def queries() -> Iterator[tuple[str, tuple]]:
                while True:
                    try:
                        yield pickle.load(spool)
                    except EOFError:
                        return

            self._db.execute_write_many(queries())

    def _write(self, query: str, params: tuple) -> None:
        if self._batch is not None:
            pickle.dump((query, params), self._batch)
        else:
            self._db.execute_write(query, params)

    def all_documents(self) -> list[DocumentRelationRecord]:
        return [
            DocumentRelationRecord(*row)
            for row in self._db.execute("SELECT doc_id, file_path, file_hash FROM documents")
        ]

    def clear_auto_relations(self) -> None:
        self._write(
            "DELETE FROM document_relations "
            "WHERE source != 'manual' AND review_status != 'confirmed'",
            (),
        )

    def clear_members(self) -> None:
        self._write("DELETE FROM document_family_members", ())

    def upsert_family(
        self,
        family_id: str,
        family_key: str,
        project_code: str,
        object_code: str,
        discipline_code: str,
        document_type: str,
        sequence_code: str,
        now: str,
    ) -> None:
        self._write(
            "INSERT OR REPLACE INTO document_families "
            "(family_id, family_key, project_code, object_code, "
            " discipline_code, document_type, sequence_code, "
            " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                family_id,
                family_key,
                project_code,
                object_code,
                discipline_code,
                document_type,
                sequence_code,
                now,
                now,
            ),
        )

    def upsert_member(
        self,
        doc_id: str,
        family_id: str,
        role: str,
        official_revision: str | None,
        construction_kind: str | None,
        construction_number: str | None,
        construction_revision: str | None,
    ) -> None:
        self._write(
            "INSERT OR REPLACE INTO document_family_members "
            "(doc_id, family_id, role, official_revision, "
            " construction_kind, construction_number, "
            " construction_revision, parse_source, parse_confidence) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'filename', 1.0)",
            (
                doc_id,
                family_id,
                role,
                official_revision,
                construction_kind,
                construction_number,
                construction_revision,
            ),
        )

    def insert_relation(
        self,
        source_doc_id: str,
        target_family_id: str | None,
        target_doc_id: str | None,
        relation_type: str,
        raw_target_code: str | None,
        source: str,
        confidence: float,
        evidence: str,
        review_status: str,
        now: str,
    ) -> None:
        self._write(
            "INSERT OR IGNORE INTO document_relations "
            "(source_doc_id, target_family_id, target_doc_id, "
            " relation_type, raw_target_code, source, confidence, "
            " evidence, review_status, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                source_doc_id,
                target_family_id,
                target_doc_id,
                relation_type,
                raw_target_code,
                source,
                confidence,
                evidence,
                review_status,
                now,
                now,
            ),
        )

    def families(self) -> dict[str, str]:
        return {
            str(row[0]): str(row[1])
            for row in self._db.execute("SELECT family_key, family_id FROM document_families")
        }

    def official_family_docs(self) -> list[OfficialFamilyDocRecord]:
        return [
            OfficialFamilyDocRecord(*row)
            for row in self._db.execute(
                "SELECT f.family_key, m.official_revision, m.doc_id "
                "FROM document_family_members m JOIN document_families f "
                "ON f.family_id=m.family_id WHERE m.role='official'"
            )
        ]

    def all_doc_paths(self) -> list[DocumentPathRecord]:
        return [
            DocumentPathRecord(*row)
            for row in self._db.execute("SELECT doc_id, file_path FROM documents")
        ]

    def pending_documents(self) -> list[DocumentRelationRecord]:
        return [
            DocumentRelationRecord(*row)
            for row in self._db.execute(
                "SELECT d.doc_id, d.file_path, d.file_hash FROM documents d "
                "LEFT JOIN document_family_members m ON m.doc_id = d.doc_id "
                "WHERE m.doc_id IS NULL"
            )
        ]

    def page_text(self, doc_id: str) -> str | None:
        rows = self._db.execute(
            "SELECT text_content FROM page_text WHERE doc_id = ? AND page_number = 0",
            (doc_id,),
        )
        return str(rows[0][0]) if rows else None

    def tqr_members(self) -> list[OfficialFamilyDocRecord]:
        return [
            OfficialFamilyDocRecord(*row)
            for row in self._db.execute(
                "SELECT m.doc_id, f.family_key, m.official_revision "
                "FROM document_family_members m "
                "JOIN document_families f ON f.family_id = m.family_id "
                "WHERE m.role = 'tqr'"
            )
        ]

    def delete_auto_tqr_relations(self) -> None:
        self._write(
            "DELETE FROM document_relations "
            "WHERE relation_type = 'tqr_affects' "
            "AND source != 'manual' AND review_status != 'confirmed'",
            (),
        )
