"""Импорт минимального XLSX-реестра TQR."""

from __future__ import annotations

import zipfile
from pathlib import Path

from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.tqr_registry_importer import TqrRegistryImporter


def _xlsx(path: Path) -> Path:
    workbook = (
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="214" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    rels = (
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/></Relationships>'
    )
    rows = (
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        '<row r="1"><c r="A1" t="inlineStr"><is><t>Query</t></is></c></row>'
        '<row r="2">'
        '<c r="A2" t="inlineStr"><is><t>1800-1410-214-TQR-001-C (Rev. 2)</t></is></c>'
        '<c r="B2" t="inlineStr"><is><t>214</t></is></c>'
        '<c r="D2" t="inlineStr"><is><t>1410</t></is></c>'
        '<c r="H2" t="inlineStr"><is><t>1800-1410-214-DTL-001-0</t></is></c>'
        '<c r="K2" t="inlineStr"><is><t>AS text</t></is></c>'
        '<c r="L2" t="inlineStr"><is><t>Customer text</t></is></c>'
        "</row></sheetData></worksheet>"
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("xl/workbook.xml", workbook)
        archive.writestr("xl/_rels/workbook.xml.rels", rels)
        archive.writestr("xl/worksheets/sheet1.xml", rows)
    return path


def test_import_registry_rows(tmp_path: Path) -> None:
    db = SQLiteAdapter(str(tmp_path / "dds.db"))
    DatabaseManager(db).ensure_all()
    try:
        imported = TqrRegistryImporter(db).import_file(_xlsx(tmp_path / "TQR.xlsx"))
        assert imported == 1
        row = db.execute(
            "SELECT tqr_code, registry_revision, references_raw, "
            "customer_resolution, as_resolution FROM tqr_registry_entries"
        )[0]
        assert row[0] == "1800-1410-214-TQR-001-C"
        assert row[1] == 2
        assert row[2] == "1800-1410-214-DTL-001-0"
        assert row[3] == "Customer text"
        assert row[4] == "AS text"
    finally:
        db.close()


def test_import_is_current_until_file_changes(tmp_path: Path) -> None:
    path = _xlsx(tmp_path / "TQR.xlsx")
    db = SQLiteAdapter(str(tmp_path / "dds.db"))
    DatabaseManager(db).ensure_all()
    try:
        importer = TqrRegistryImporter(db)
        assert not importer.is_current(path)
        importer.import_file(path)
        assert importer.is_current(path)
        path.touch()
        import os

        os.utime(path, (path.stat().st_atime, path.stat().st_mtime + 10))
        assert not importer.is_current(path)
    finally:
        db.close()


def test_import_invalidates_all_tqr_resolution_cache(tmp_path: Path) -> None:
    path = _xlsx(tmp_path / "TQR.xlsx")
    db = SQLiteAdapter(str(tmp_path / "dds.db"))
    DatabaseManager(db).ensure_all()
    try:
        importer = TqrRegistryImporter(db)
        importer.import_file(path)
        db.execute_write(
            "INSERT INTO documents (doc_id, file_path, file_hash, "
            "file_size, page_count, indexed_at, last_modified) "
            "VALUES ('d', 'TQR из OT/1800-1410-214-TQR-001-C.pdf', "
            "'h', 1, 1, '', '')"
        )
        db.execute_write(
            "INSERT INTO tqr_resolutions "
            "(doc_id, customer_resolution, as_resolution, source, "
            " extracted_at, confidence, pages) "
            "VALUES ('d','old','','page_text','now',1.0,'0')"
        )
        importer.import_file(path)
        assert db.execute("SELECT COUNT(*) FROM tqr_resolutions")[0][0] == 0
    finally:
        db.close()
