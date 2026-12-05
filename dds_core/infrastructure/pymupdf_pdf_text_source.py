"""PDF page-text adapter used by DWG text correlation."""

from __future__ import annotations

from .pymupdf_text_extractor import PyMuPDFTextExtractor


class PyMuPDFPdfTextSource:
    """Thin adapter over the existing PyMuPDF document abstraction."""

    def __init__(self, extractor: PyMuPDFTextExtractor | None = None) -> None:
        self._extractor = extractor or PyMuPDFTextExtractor()

    def page_texts(self, path: str) -> tuple[str, ...]:
        document = self._extractor.open_document(path)
        try:
            return tuple(document.get_page_text(index) for index in range(document.page_count()))
        finally:
            document.close()
