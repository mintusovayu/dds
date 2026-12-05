"""Экспорт комплекта: ZIP и объединённый PDF."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pymupdf
from dds_core.infrastructure.document_set_export_service import (
    DocumentSetExportService,
)


class _Repo:
    def __init__(self, rows, native):
        self.rows = rows
        self.native = native

    def set_all_members(self, set_prefix: str):
        return [row for row in self.rows if row[0].startswith(set_prefix)]

    def native_for_docs(self, doc_ids):
        return {doc_id: self.native[doc_id] for doc_id in doc_ids if doc_id in self.native}


def _pdf(path: Path, text: str) -> None:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    doc.save(str(path))
    doc.close()


def _row(key, doc_id, role, rev, path):
    return (key, doc_id, role, rev, "", "", path, 1, 1)


def test_zip_and_merged_pdf(tmp_path: Path) -> None:
    (tmp_path / "pdf").mkdir()
    (tmp_path / "native").mkdir()
    _pdf(tmp_path / "pdf" / "dtl-c.pdf", "DTL C")
    _pdf(tmp_path / "pdf" / "dtl-0.pdf", "DTL 0")
    _pdf(tmp_path / "pdf" / "gen.pdf", "GEN")
    _pdf(tmp_path / "pdf" / "as.pdf", "AS")
    _pdf(tmp_path / "pdf" / "fd.pdf", "FD")
    _pdf(tmp_path / "pdf" / "tqr.pdf", "TQR")
    (tmp_path / "native" / "dtl.dwg").write_bytes(b"dwg")

    rows = [
        _row("1800-1000-270-DTL-001", "dtl0", "official", "0", "pdf/dtl-0.pdf"),
        _row("1800-1000-270-DTL-001", "dtlc", "official", "C", "pdf/dtl-c.pdf"),
        _row("1800-1000-270-GEN-001", "gen", "official", "C", "pdf/gen.pdf"),
        _row("1800-1000-270-DTL-001", "as", "as", "C", "pdf/as.pdf"),
        _row("1800-1000-270-DTL-001", "fd", "fd", "C", "pdf/fd.pdf"),
        _row("1800-1000-270-TQR-001", "tqr", "tqr", "C", "pdf/tqr.pdf"),
    ]
    native = {"dtlc": ("dtlc", "native/dtl.dwg", ".dwg", 3, "exact", 1.0, "")}
    service = DocumentSetExportService(_Repo(rows, native), tmp_path)

    archive, archive_name = service.build_zip("1800-1000-270")
    try:
        assert archive_name == "1800-1000-270.zip"
        with zipfile.ZipFile(archive) as zf:
            names = set(zf.namelist())
        assert "1800-1000-270-DTL-001/dtl-c.pdf" in names
        assert "1800-1000-270-DTL-001/dtl.dwg" in names
        assert "1800-1000-270-DTL-001_AS/as.pdf" in names
        assert "1800-1000-270-DTL-001_FD/fd.pdf" in names
        assert "1800-1000-270-TQR-001_TQR/tqr.pdf" in names
        assert "1800-1000-270-DTL-001/dtl-0.pdf" not in names
        assert "manifest.txt" in names
    finally:
        archive.unlink(missing_ok=True)

    pdf, pdf_name = service.build_merged_pdf("1800-1000-270")
    try:
        assert pdf_name == "1800-1000-270.pdf"
        doc = pymupdf.open(str(pdf))
        try:
            assert doc.page_count == 4  # DTL-C + GEN + AS + FD, без TQR
            titles = [entry[1] for entry in doc.get_toc()]
            assert "dtl-c" in titles
            assert "as" in titles
            assert "fd" in titles
            assert all("official" not in title.lower() for title in titles)
        finally:
            doc.close()
    finally:
        pdf.unlink(missing_ok=True)
