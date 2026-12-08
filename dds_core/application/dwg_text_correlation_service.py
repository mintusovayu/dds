# Known-inactive DWG text subsystem; ask before deletion (see docs/dead-code-known-inactive.md).
"""Application service comparing effective DWG text with a PDF text layer."""

from __future__ import annotations

from ..domain.dwg import DwgArtifact
from ..domain.dwg_text import (
    DwgTextCorrelation,
    IPdfTextSource,
    IStoredTextSource,
    correlate_text_units,
)


class DwgTextCorrelationService:
    """Correlate one artifact with page text from an injected PDF source."""

    def __init__(self, pdf_source: IPdfTextSource | IStoredTextSource | None = None) -> None:
        self._pdf_source = pdf_source

    def correlate(self, artifact: DwgArtifact, pdf_path: str) -> DwgTextCorrelation:
        source = self._pdf_source
        if source is None or not hasattr(source, "page_texts"):
            raise ValueError("PDF text source is not configured")
        return self.correlate_pages(artifact, source.page_texts(pdf_path))

    def correlate_stored(
        self, artifact: DwgArtifact, doc_id: str, stored: IStoredTextSource
    ) -> DwgTextCorrelation:
        """Correlate with the DDS page_text layer instead of a PDF file."""
        return self.correlate_pages(artifact, stored.page_texts_for_doc(doc_id))

    @staticmethod
    def correlate_pages(
        artifact: DwgArtifact, pages: tuple[str, ...]
    ) -> DwgTextCorrelation:
        return correlate_text_units(artifact.file.path, artifact.text_units, pages)
