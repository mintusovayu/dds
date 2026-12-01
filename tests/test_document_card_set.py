"""Комплект документации в карточке: фактические документы + GEN."""

from __future__ import annotations

from pathlib import Path

import pytest
from dds_core.application.document_card_query import DocumentCardQuery
from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_document_card_repository import (
    SqliteDocumentCardRepository,
)


@pytest.fixture
def db(tmp_path: Path):
    adapter = SQLiteAdapter(str(tmp_path / "card-set.db"))
    DatabaseManager(adapter).ensure_all()
    try:
        yield adapter
    finally:
        adapter.close()


def _doc(db: SQLiteAdapter, doc_id: str, path: str) -> None:
    db.execute_write(
        "INSERT INTO documents (doc_id,file_path,file_hash,file_size,"
        "page_count,indexed_at,last_modified) VALUES (?,?,?,?,1,'','')",
        (doc_id, path, f"h-{doc_id}", 10),
    )


def _family(
    db: SQLiteAdapter,
    family_id: str,
    key: str,
    *,
    doc_type: str,
) -> None:
    parts = key.split("-")
    db.execute_write(
        "INSERT INTO document_families (family_id,family_key,project_code,"
        "object_code,discipline_code,document_type,sequence_code,"
        "created_at,updated_at) VALUES (?,?,?,?,?,?,?,'','')",
        (
            family_id,
            key,
            parts[0],
            parts[1],
            parts[2],
            doc_type,
            parts[4] if len(parts) > 4 else "",
        ),
    )


def _member(
    db: SQLiteAdapter,
    doc_id: str,
    family_id: str,
    *,
    role: str = "official",
    revision: str = "0",
) -> None:
    db.execute_write(
        "INSERT INTO document_family_members (doc_id,family_id,role,"
        "official_revision,construction_kind,construction_number,"
        "construction_revision,parse_source,parse_confidence) "
        "VALUES (?,?,?,?,'','','','filename',1.0)",
        (doc_id, family_id, role, revision),
    )


def _identifier(db: SQLiteAdapter, doc_id: str, page: int, code: str, offset: int) -> None:
    db.execute_write(
        "INSERT INTO document_identifiers (doc_id,page_number,start_offset,"
        "end_offset,original,skeleton,features) VALUES (?,?,?,?,?,?,?)",
        (doc_id, page, offset, offset + len(code), code, code, "digit,separator"),
    )


def _seed(db: SQLiteAdapter) -> None:
    _doc(db, "d0", "РД/1800-2810-270-DTL-001-0.pdf")
    _doc(db, "dC", "РД/1800-2810-270-DTL-001-C.pdf")
    _doc(db, "dAS", "РД/1800-2810-270-DTL-001-C-AS.pdf")
    _doc(db, "dGEN", "РД/1800-2810-270-GEN-001-C.pdf")
    _doc(db, "dCAL", "РД/1800-2810-270-CAL-001-C.pdf")
    _doc(db, "dTQR", "TQR/1800-2810-270-TQR-001-C.pdf")

    _family(db, "fDTL", "1800-2810-270-DTL-001", doc_type="DTL")
    _family(db, "fGEN", "1800-2810-270-GEN-001", doc_type="GEN")
    _family(db, "fCAL", "1800-2810-270-CAL-001", doc_type="CAL")
    _family(db, "fTQR", "1800-2810-270-TQR-001", doc_type="TQR")

    _member(db, "d0", "fDTL", revision="0")
    _member(db, "dC", "fDTL", revision="C")
    _member(db, "dAS", "fDTL", role="as", revision="C")
    _member(db, "dGEN", "fGEN", revision="C")
    _member(db, "dCAL", "fCAL", revision="C")
    _member(db, "dTQR", "fTQR", revision="C")

    _identifier(db, "dGEN", 0, "1800-2810-270-DTL-001", 10)
    _identifier(db, "dGEN", 0, "1800-2810-270-CAL-001", 40)
    _identifier(db, "dGEN", 0, "1800-2810-270-DTL-003", 70)
    _identifier(db, "dGEN", 0, "1800-3810-270-SPC-001", 100)
    _identifier(db, "dGEN", 0, "1800-2810-270-TQR-001", 130)


def test_set_combines_actual_docs_and_gen_missing(db: SQLiteAdapter) -> None:
    _seed(db)
    db.execute_write(
        "INSERT INTO tag_evidence (tag, kind, field, value, doc_id, page, "
        "doc_title, file_path, snippet, confidence) "
        "VALUES ('1550-XV-0008', 'context', 'snippet', 'valve', 'd0', 0, "
        "'doc', 'doc.pdf', '', 0.5)"
    )
    card = DocumentCardQuery(SqliteDocumentCardRepository(db)).get_card("d0")
    assert card is not None
    document_set = card["document_set"]
    assert document_set is not None
    assert document_set["set_key"] == "1800-2810-270"
    assert document_set["active_doc_id"] == "d0"
    assert document_set["gen_doc_id"] == "dGEN"
    assert document_set["gen_revision"] == "C"
    assert document_set["related_tags"] == ["1550-XV-0008"]
    assert document_set["counts"] == {
        "positions": 4,
        "documents": 4,
        "listed_in_gen": 3,
        "missing": 1,
    }

    items = {item["family_key"]: item for item in document_set["items"]}
    assert items["1800-2810-270-DTL-001"]["source"] == "actual+gen"
    assert [rev["doc_id"] for rev in items["1800-2810-270-DTL-001"]["revisions"]] == [
        "d0",
        "dC",
    ]
    assert items["1800-2810-270-DTL-001"]["current"] is True
    assert items["1800-2810-270-DTL-001"]["missing"] is False
    assert items["1800-2810-270-DTL-003"]["missing"] is True
    assert items["1800-2810-270-DTL-003"]["revisions"] == []
    assert items["1800-2810-270-DTL-003"]["source"] == "gen"
    assert "1800-2810-270-TQR-001" not in items
    assert "1800-2810-270-AS-001" not in items
    assert "1800-3810-270-SPC-001" not in items

    from dds_web.schemas.documents import DocumentCardResponse

    payload = DocumentCardResponse.model_validate(card)
    assert payload.document_set is not None
    assert payload.document_set.set_key == "1800-2810-270"
    assert payload.document_set.counts.positions == 4
    assert payload.document_set.related_tags == ["1550-XV-0008"]


def test_set_absent_without_family(db: SQLiteAdapter) -> None:
    _doc(db, "orphan", "other/orphan.pdf")
    card = DocumentCardQuery(SqliteDocumentCardRepository(db)).get_card("orphan")
    assert card is not None
    assert "document_set" not in card


def test_set_members_uses_bounded_family_key_range() -> None:
    class _Capture:
        def __init__(self) -> None:
            self.query = ""
            self.params: tuple[str, ...] = ()

        def execute(self, query: str, params: tuple = ()) -> list:
            self.query = query
            self.params = params
            return []

    capture = _Capture()
    repo = SqliteDocumentCardRepository(capture)  # type: ignore[arg-type]
    repo.set_members("1800-2810-270")
    assert "family_key LIKE" not in capture.query
    assert "f.family_key >= ? AND f.family_key < ?" in capture.query
    assert capture.params == ("1800-2810-270-", "1800-2810-270.")
