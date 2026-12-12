"""Импорт RB_DocCard: сопоставление и обновление метаданных."""

from __future__ import annotations

from pathlib import Path

from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.rb_doc_card_importer import (
    RbDocCardImporter,
    document_code_candidates,
    normalize_object_code,
)
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from openpyxl import Workbook


def _workbook(path: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.append(
        [
            "DocCardName",
            "WBScode",
            "Discipline",
            "DocTitle",
            "ObjectCode",
        ]
    )
    ws.append(["A9PKS300-3100-225-PFD-001", "3100", "225", "PUMP HOUSE", "04a"])
    ws.append(["A9PKS300-3200-250-PFD-002", "3200", "250", "CRUSHER", "N/A"])
    ws.append(["A9PKS300-9999-999-PFD-999", "9999", "999", "MISSING", "99"])
    wb.save(path)


def test_object_code_na_variants_are_empty() -> None:
    assert normalize_object_code("N/A") == ""
    assert normalize_object_code("na") == ""
    assert normalize_object_code("N.A.") == ""
    assert normalize_object_code("—") == ""
    assert normalize_object_code("4a") == "4a"


def test_code_candidates_strip_revision() -> None:
    assert "A9PKS3003100225PFD001" in document_code_candidates(
        r"TDM\A9PKS300-3100-225-PFD-001-0_Z1.PDF"
    )


def test_preview_and_apply(tmp_path: Path) -> None:
    db_path = tmp_path / "dds.db"
    db = SQLiteAdapter(str(db_path))
    DatabaseManager(db).ensure_all()
    rows = [
        ("d1", r"TDM\A9PKS300-3100-225-PFD-001-0.PDF"),
        ("d2", r"TDM\A9PKS300-3100-225-PFD-001-1.PDF"),
        ("d3", r"TDM\A9PKS300-3200-250-PFD-002-0.PDF"),
        ("d4", r"TDM\1800-0000-265-TQR-001-C.pdf"),
    ]
    for doc_id, path in rows:
        db.execute_write(
            "INSERT INTO documents "
            "(doc_id, file_path, file_hash, object_code, discipline_code, "
            " document_type_code) VALUES (?, ?, ?, ?, ?, ?)",
            (doc_id, path, doc_id, "0000", "265", "PFD"),
        )
    xlsx = tmp_path / "RB_DocCard.xlsx"
    _workbook(xlsx)
    importer = RbDocCardImporter(db)

    preview = importer.preview(xlsx)

    assert preview["rows"] == 3
    assert preview["matched_rows"] == 2
    assert preview["missing_rows"] == 1
    assert preview["matched_documents"] == 3
    assert preview["wbs_changes"] == 3

    applied = importer.apply(xlsx)
    assert applied["updated_documents"] == 3
    updated = {
        str(row[0]): (str(row[1]), str(row[2]), str(row[3]), str(row[4]))
        for row in db.execute(
            "SELECT doc_id, object_code, discipline_code, doc_title, "
            "building_object_code FROM documents"
        )
    }
    assert updated["d1"] == ("3100", "225", "PUMP HOUSE", "04a")
    assert updated["d2"] == ("3100", "225", "PUMP HOUSE", "04a")
    assert updated["d3"] == ("3200", "250", "CRUSHER", "")
    assert updated["d4"] == ("0000", "265", "", "None")
    title_hits = db.execute(
        "SELECT COUNT(*) FROM document_search_fts WHERE document_search_fts MATCH ?",
        ("PUMP",),
    )
    assert int(title_hits[0][0]) >= 1

    second = importer.apply(xlsx)
    assert second["updated_documents"] == 0
    db.close()


def test_apply_propagates_doc_card_to_family_revisions(tmp_path: Path) -> None:
    db = SQLiteAdapter(str(tmp_path / "dds_family.db"))
    DatabaseManager(db).ensure_all()
    try:
        for doc_id, path in (
            ("latest", r"TDM\A9PKS300-3100-225-PFD-001-1.PDF"),
            ("older", r"TDM\A9PKS300-3100-225-PFD-001-0.PDF"),
            ("tqr", r"TDM\A9PKS300-3100-225-TQR-001-C.PDF"),
        ):
            db.execute_write(
                "INSERT INTO documents (doc_id, file_path, file_hash) VALUES (?, ?, ?)",
                (doc_id, path, doc_id),
            )
        db.execute_write(
            "INSERT INTO document_families "
            "(family_id, family_key, project_code, object_code, discipline_code, "
            "document_type, sequence_code, created_at, updated_at) "
            "VALUES ('f1', 'k1', 'A9PKS300', '3100', '225', 'PFD', '001', "
            "datetime('now'), datetime('now'))"
        )
        for doc_id, role in (("latest", "official"), ("older", "official"), ("tqr", "tqr")):
            db.execute_write(
                "INSERT INTO document_family_members "
                "(doc_id, family_id, role, parse_source) VALUES (?, 'f1', ?, 'filename')",
                (doc_id, role),
            )
        xlsx = tmp_path / "RB_Family.xlsx"
        _workbook(xlsx)
        importer = RbDocCardImporter(db)
        result = importer.apply(xlsx)
        assert result["updated_documents"] == 2
        rows = {
            str(row[0]): (str(row[1]), str(row[2]))
            for row in db.execute(
                "SELECT doc_id, COALESCE(object_code, ''), COALESCE(doc_title, '') FROM documents"
            )
        }
        assert rows["latest"] == ("3100", "PUMP HOUSE")
        assert rows["older"] == ("3100", "PUMP HOUSE")
        assert rows["tqr"] == ("", "")
        assert importer.apply(xlsx)["updated_documents"] == 0
    finally:
        db.close()
