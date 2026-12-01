"""Открытие PDF из уже прочитанных байтов."""

from __future__ import annotations

import pymupdf
from dds_core.infrastructure.pymupdf_text_extractor import PyMuPDFTextExtractor


def test_open_document_from_bytes() -> None:
    source = pymupdf.open()
    page = source.new_page()
    page.insert_text((72, 72), "BYTES OPEN")
    data = source.tobytes()
    source.close()

    extractor = PyMuPDFTextExtractor()
    document = extractor.open_document_from_bytes(data, "memory.pdf")
    try:
        assert document.page_count() == 1
        assert "BYTES OPEN" in document.get_page_text(0)
    finally:
        document.close()
