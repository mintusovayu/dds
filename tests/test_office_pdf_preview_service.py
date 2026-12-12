"""Cache and safety tests for the LibreOffice PDF preview service."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pymupdf
import pytest
from dds_core.application.documents.office_pdf_preview_service import (
    OfficePdfError,
    OfficePdfPreviewService,
)


class FakeConverter:
    def __init__(self, pages: int = 1) -> None:
        self.pages = pages
        self.calls = 0
        self.fail = False
        self.version_calls = 0

    async def version(self) -> str:
        self.version_calls += 1
        return "LibreOffice-test"

    async def convert(self, source: Path, workdir: Path, *, timeout: float | None = None) -> Path:
        self.calls += 1
        if self.fail:
            raise RuntimeError("boom")
        output_dir = workdir / "out"
        output_dir.mkdir(parents=True, exist_ok=True)
        output = output_dir / f"{source.stem}.pdf"
        document = pymupdf.open()
        for index in range(self.pages):
            page = document.new_page()
            page.insert_text((72, 72), f"page {index + 1}")
        document.save(output)
        document.close()
        return output


def _docx(path: Path) -> Path:
    from docx import Document

    document = Document()
    document.add_paragraph("preview")
    document.save(path)
    return path


def test_converts_and_caches(tmp_path: Path) -> None:
    converter = FakeConverter()
    service = OfficePdfPreviewService(converter, tmp_path / "cache")
    source = _docx(tmp_path / "a.docx")
    first = asyncio.run(service.prepare(source))
    second = asyncio.run(service.prepare(source))
    assert first.page_count == 1
    assert first.from_cache is False
    assert second.from_cache is True
    assert converter.calls == 1
    assert converter.version_calls >= 1


def test_cache_invalidated_when_source_changes(tmp_path: Path) -> None:
    converter = FakeConverter()
    service = OfficePdfPreviewService(converter, tmp_path / "cache")
    source = _docx(tmp_path / "a.docx")
    asyncio.run(service.prepare(source))
    from docx import Document

    document = Document(source)
    document.add_paragraph("changed")
    document.save(source)
    result = asyncio.run(service.prepare(source))
    assert result.from_cache is False
    assert converter.calls == 2


def test_doc_legacy_is_accepted(tmp_path: Path) -> None:
    converter = FakeConverter()
    service = OfficePdfPreviewService(converter, tmp_path / "cache")
    source = tmp_path / "old.doc"
    source.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 32)
    result = asyncio.run(service.prepare(source))
    assert result.source_suffix == ".doc"


def test_too_many_pages_rejected(tmp_path: Path) -> None:
    converter = FakeConverter(pages=3)
    service = OfficePdfPreviewService(converter, tmp_path / "cache", max_pages=2)
    with pytest.raises(OfficePdfError, match="страниц"):
        asyncio.run(service.prepare(_docx(tmp_path / "a.docx")))


def test_invalid_pdf_rejected(tmp_path: Path) -> None:
    class BrokenConverter(FakeConverter):
        async def convert(
            self, source: Path, workdir: Path, *, timeout: float | None = None
        ) -> Path:
            out = workdir / "out"
            out.mkdir(parents=True, exist_ok=True)
            path = out / "broken.pdf"
            path.write_bytes(b"not-a-pdf")
            return path

    service = OfficePdfPreviewService(BrokenConverter(), tmp_path / "cache")
    with pytest.raises(OfficePdfError, match="PDF"):
        asyncio.run(service.prepare(_docx(tmp_path / "a.docx")))
