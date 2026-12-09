"""PDF render safety guards."""

from __future__ import annotations

from pathlib import Path

import pymupdf
from dds_core.infrastructure.pymupdf_text_extractor import PyMuPDFTextExtractor


def test_encrypted_pdf_is_exposed_as_encrypted(tmp_path: Path) -> None:
    path = tmp_path / "secret.pdf"
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "secret")
    document.save(
        path,
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        owner_pw="owner",
        user_pw="user",
    )
    document.close()
    opened = PyMuPDFTextExtractor().open_document(str(path))
    try:
        assert opened.is_encrypted() is True
    finally:
        opened.close()
