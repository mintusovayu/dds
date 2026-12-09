"""Aggressive/corrupt input regressions for archive, office and PDF paths."""

from __future__ import annotations

import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from dds_core.infrastructure.archive_service import ArchiveError, ArchiveService
from dds_core.application.documents.office_preview_service import (
    OfficePreviewError,
    OfficePreviewService,
)
from dds_core.infrastructure.pymupdf_text_extractor import PyMuPDFTextExtractor
from dds_web.document_paths import resolve_runtime_path
from fastapi import HTTPException


def test_truncated_zip_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "broken.zip"
    path.write_bytes(b"PK\x03\x04broken")
    with pytest.raises(ArchiveError):
        ArchiveService(tmp_path / "cache").entries(path)


def test_empty_zip_has_no_entries(tmp_path: Path) -> None:
    path = tmp_path / "empty.zip"
    with zipfile.ZipFile(path, "w"):
        pass
    assert ArchiveService(tmp_path / "cache").entries(path) == []


def test_extract_rejects_actual_size_over_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "big.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("a.dwg", b"0123456789")
    monkeypatch.setattr("dds_core.infrastructure.archive_service._MAX_DWG", 4)
    with pytest.raises(ArchiveError, match="too large"):
        ArchiveService(tmp_path / "cache").extract(path, "a.dwg")


def test_truncated_pdf_does_not_open(tmp_path: Path) -> None:
    path = tmp_path / "broken.pdf"
    path.write_bytes(b"%PDF-1.7\nbroken")
    with pytest.raises(RuntimeError):
        PyMuPDFTextExtractor().open_document(str(path))


def test_invalid_ooxml_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "broken.docx"
    path.write_bytes(b"not a zip")
    with pytest.raises(OfficePreviewError, match="OOXML"):
        OfficePreviewService().read(path)


def test_path_with_nul_is_rejected(tmp_path: Path) -> None:
    ctx = SimpleNamespace(rd_directory=str(tmp_path))
    with pytest.raises(HTTPException) as exc:
        resolve_runtime_path(ctx, "bad\x00name.pdf")
    assert exc.value.status_code == 403
