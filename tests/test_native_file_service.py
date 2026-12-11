"""Сервис и репозиторий native-копий."""

from __future__ import annotations

from pathlib import Path

from dds_core.application.documents.editable_file_service import EditableFileService
from dds_core.domain.models import DocumentMetadata
from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.file_scanner import DirectoryScanner
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_native_file_repository import (
    SqliteNativeFileRepository,
)


class _Docs:
    def __init__(self, rows: dict[str, DocumentMetadata]) -> None:
        self._rows = rows

    def load_all(self) -> dict[str, DocumentMetadata]:
        return self._rows


class _NativeRepo:
    def __init__(self) -> None:
        self.rows: list[tuple] = []

    def replace_all(self, rows: list[tuple]) -> None:
        self.rows = rows


class _LinkRepo:
    def __init__(self) -> None:
        self.rows: list[tuple] = []

    def replace_all(self, rows: list[tuple]) -> None:
        self.rows = rows

    def for_dwg(self, dwg_path: str) -> tuple | None:
        return None

    def for_pdf(self, pdf_path: str) -> list[tuple]:
        return []

    def count(self) -> dict[str, int]:
        return {"total": len(self.rows), "unmatched": 0, "ambiguous": 0}


def _meta(doc_id: str) -> DocumentMetadata:
    return DocumentMetadata(doc_id=doc_id, file_hash="h", cached_size=1, cached_mtime="t")


def test_rebuild_matches_native_files(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "1800-1410-214-DTL-001-0.pdf").write_bytes(b"pdf")
    (tmp_path / "docs" / "1800-1410-214-DTL-001-0_NATIVE.dwg").write_bytes(b"dwg")
    native = _NativeRepo()
    service = EditableFileService(
        DirectoryScanner(),
        _Docs({"docs/1800-1410-214-DTL-001-0.pdf": _meta("d1")}),
        native,
        str(tmp_path),
    )

    result = service.rebuild()

    assert result["matched"] == 1
    assert native.rows[0][0] == "d1"
    assert native.rows[0][1].endswith("_NATIVE.dwg")


def test_v1_builds_audit_and_best_native(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    base = "docs/1800-1410-214-DTL-001-0"
    (tmp_path / "docs" / "1800-1410-214-DTL-001-0.pdf").write_bytes(b"pdf")
    (tmp_path / "docs" / "1800-1410-214-DTL-001-0_TRANSLATION.pdf").write_bytes(b"pdf")
    (tmp_path / "docs" / "1800-1410-214-DTL-001-0_NATIVE.dwg").write_bytes(b"dwg")
    (tmp_path / "docs" / "1800-1410-214-DTL-001-0_NATIVE_EN.dwg").write_bytes(b"dwg")
    (tmp_path / "docs" / "A9PK-EC003-00002-0.DWG").write_bytes(b"dwg")
    native = _NativeRepo()
    links = _LinkRepo()
    docs = _Docs(
        {
            base + ".pdf": _meta("d1"),
            base + "_TRANSLATION.pdf": _meta("d2"),
        }
    )
    service = EditableFileService(
        DirectoryScanner(),
        docs,
        native,
        str(tmp_path),
        dwg_pdf_link_repository=links,
        dwg_pdf_policy="v1",
    )
    result = service.rebuild()
    assert result["audit"] == 3
    assert result["audit_unmatched"] == 1
    assert result["matched"] == 2
    assert len(links.rows) == 3
    assert len(native.rows) == 2
    by_doc = {row[0]: row[1] for row in native.rows}
    assert by_doc["d1"].endswith("_NATIVE.dwg")
    assert by_doc["d2"].endswith("_NATIVE_EN.dwg")


def test_shadow_builds_audit_but_keeps_legacy_native(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    base = "docs/1800-1410-214-DTL-001-0"
    (tmp_path / "docs" / "1800-1410-214-DTL-001-0.pdf").write_bytes(b"pdf")
    (tmp_path / "docs" / "1800-1410-214-DTL-001-0_TRANSLATION.pdf").write_bytes(b"pdf")
    (tmp_path / "docs" / "1800-1410-214-DTL-001-0_NATIVE.dwg").write_bytes(b"dwg")
    (tmp_path / "docs" / "1800-1410-214-DTL-001-0_NATIVE_EN.dwg").write_bytes(b"dwg")
    native = _NativeRepo()
    links = _LinkRepo()
    docs = _Docs(
        {
            base + ".pdf": _meta("d1"),
            base + "_TRANSLATION.pdf": _meta("d2"),
        }
    )
    service = EditableFileService(
        DirectoryScanner(),
        docs,
        native,
        str(tmp_path),
        dwg_pdf_link_repository=links,
        dwg_pdf_policy="shadow",
    )
    result = service.rebuild()
    assert result["audit"] == 2
    assert len(links.rows) == 2
    # Role-aware matcher recognises _NATIVE_EN as a translation native.
    assert len(native.rows) == 2


def test_v1_requires_link_repository(tmp_path: Path) -> None:
    import pytest

    with pytest.raises(ValueError, match="v1 требует"):
        EditableFileService(
            DirectoryScanner(),
            _Docs({}),
            _NativeRepo(),
            str(tmp_path),
            dwg_pdf_policy="v1",
        )


def test_missing_directory_does_not_wipe_associations(tmp_path: Path) -> None:
    native = _NativeRepo()
    service = EditableFileService(DirectoryScanner(), _Docs({}), native, str(tmp_path / "missing"))
    assert service.rebuild()["skipped"] == 1
    assert native.rows == []


def test_native_repository_roundtrip(tmp_path: Path) -> None:
    adapter = SQLiteAdapter(str(tmp_path / "native.db"))
    try:
        DatabaseManager(adapter).ensure_all()
        adapter.execute_write(
            "INSERT INTO documents (doc_id,file_path,file_hash,file_size,"
            "page_count,indexed_at,last_modified) VALUES ('d','a.pdf','h',1,1,'','')"
        )
        repo = SqliteNativeFileRepository(adapter)
        repo.replace_all([("d", "a_NATIVE.dwg", ".dwg", 10, "exact", 1.0, "t")])
        assert repo.for_doc("d")[1] == "a_NATIVE.dwg"
        assert repo.for_docs(["d", "missing"])["d"][2] == ".dwg"
        repo.replace_all([])
        assert repo.for_doc("d") is None
    finally:
        adapter.close()


def test_card_exposes_native_fields(tmp_path: Path) -> None:
    from dds_core.application.document_card_query import DocumentCardQuery
    from dds_core.infrastructure.sqlite_document_card_repository import (
        SqliteDocumentCardRepository,
    )

    adapter = SQLiteAdapter(str(tmp_path / "card.db"))
    try:
        DatabaseManager(adapter).ensure_all()
        adapter.execute_write(
            "INSERT INTO documents (doc_id,file_path,file_hash,file_size,"
            "page_count,indexed_at,last_modified) VALUES "
            "('d1','a.pdf','h1',1,1,'',''),"
            "('d2','a-AS.pdf','h2',1,1,'','')"
        )
        adapter.execute_write(
            "INSERT INTO document_families (family_id,family_key,project_code,"
            "object_code,discipline_code,document_type,sequence_code,"
            "created_at,updated_at) VALUES ('f','a','','','','','','','')"
        )
        adapter.execute_write(
            "INSERT INTO document_family_members (doc_id,family_id,role,"
            "official_revision,construction_kind,construction_number,"
            "construction_revision,parse_source,parse_confidence) VALUES "
            "('d1','f','official','0','','','','filename',1.0),"
            "('d2','f','as','0','AS','001','1','filename',1.0)"
        )
        repo = SqliteNativeFileRepository(adapter)
        repo.replace_all([("d1", "a_NATIVE.dwg", ".dwg", 10, "exact", 1.0, "t")])
        card = DocumentCardQuery(SqliteDocumentCardRepository(adapter)).get_card("d1")
        assert card is not None
        assert card["document"]["native_file_name"] == "a_NATIVE.dwg"
        assert card["family"]["official_revisions"][0]["native_file_path"] == "a_NATIVE.dwg"
    finally:
        adapter.close()


def test_native_path_is_unique(tmp_path: Path) -> None:
    import sqlite3

    adapter = SQLiteAdapter(str(tmp_path / "unique.db"))
    try:
        DatabaseManager(adapter).ensure_all()
        adapter.execute_write(
            "INSERT INTO documents (doc_id,file_path,file_hash,file_size,"
            "page_count,indexed_at,last_modified) VALUES "
            "('d1','a.pdf','h1',1,1,'',''),('d2','b.pdf','h2',1,1,'','')"
        )
        repo = SqliteNativeFileRepository(adapter)
        try:
            repo.replace_all(
                [
                    ("d1", "same_NATIVE.dwg", ".dwg", 1, "exact", 1.0, "t"),
                    ("d2", "same_NATIVE.dwg", ".dwg", 1, "exact", 1.0, "t"),
                ]
            )
        except sqlite3.IntegrityError:
            pass
        else:
            raise AssertionError("native path uniqueness is not enforced")
    finally:
        adapter.close()


def test_zip_archive_is_matched_as_native(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "1800-1410-214-DTL-001-0.pdf").write_bytes(b"pdf")
    (tmp_path / "docs" / "1800-1410-214-DTL-001-0_NATIVE.zip").write_bytes(b"PK")
    native = _NativeRepo()
    service = EditableFileService(
        DirectoryScanner(),
        _Docs({"docs/1800-1410-214-DTL-001-0.pdf": _meta("d1")}),
        native,
        str(tmp_path),
    )

    result = service.rebuild()

    assert result["matched"] == 1
    assert native.rows[0][1].endswith(".zip")
    assert native.rows[0][2] == ".zip"


def test_v1_includes_zip_when_no_dwg(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    base = "docs/1800-1410-214-DTL-002-0"
    (tmp_path / "docs" / "1800-1410-214-DTL-002-0.pdf").write_bytes(b"pdf")
    (tmp_path / "docs" / "1800-1410-214-DTL-002-0_NATIVE.zip").write_bytes(b"PK")
    native = _NativeRepo()
    links = _LinkRepo()
    service = EditableFileService(
        DirectoryScanner(),
        _Docs({base + ".pdf": _meta("d2")}),
        native,
        str(tmp_path),
        dwg_pdf_link_repository=links,
        dwg_pdf_policy="v1",
    )

    result = service.rebuild()

    assert result["audit"] == 0
    assert result["matched"] == 1
    assert native.rows[0][1].endswith(".zip")
    assert native.rows[0][2] == ".zip"


def test_card_exposes_all_editable_files(tmp_path: Path) -> None:
    from dds_core.application.document_card_query import DocumentCardQuery
    from dds_core.infrastructure.sqlite_document_card_repository import (
        SqliteDocumentCardRepository,
    )
    from dds_core.infrastructure.sqlite_editable_file_repository import (
        SqliteEditableFileRepository,
    )

    adapter = SQLiteAdapter(str(tmp_path / "card-editable.db"))
    try:
        DatabaseManager(adapter).ensure_all()
        adapter.execute_write(
            "INSERT INTO documents (doc_id,file_path,file_hash,file_size,"
            "page_count,indexed_at,last_modified) VALUES "
            "('d1','a.pdf','h1',1,1,'','')"
        )
        editable = SqliteEditableFileRepository(adapter)
        editable.replace_all([
            ("d1", "a_NATIVE.dwg", ".dwg", "primary_native", "", 1, 10, "exact", 1.0, "t"),
            ("d1", "a_NATIVE.docx", ".docx", "primary_native", "", 0, 20, "exact", 0.99, "t"),
        ])
        card = DocumentCardQuery(
            SqliteDocumentCardRepository(adapter),
            editable_repository=editable,
        ).get_card("d1")
        assert card is not None
        assert len(card["document"]["editable_files"]) == 2
        assert card["document"]["editable_files"][0]["file_name"] == "a_NATIVE.dwg"
    finally:
        adapter.close()
