"""One-document DWG text indexing use case for the viewer/API."""

from __future__ import annotations

from pathlib import Path

from ..domain.dwg_text import IStoredTextSource
from ..domain.maintenance import INativeFileRepository
from .dwg_extraction_service import DwgExtractionService
from .dwg_text_correlation_service import DwgTextCorrelationService
from .dwg_text_index_service import DwgTextIndexService


class DwgTextIndexingService:
    """Resolve one document's native DWG and persist its effective text."""

    def __init__(
        self,
        extractor: DwgExtractionService,
        correlator: DwgTextCorrelationService,
        indexer: DwgTextIndexService,
        native_repository: INativeFileRepository,
        stored_text: IStoredTextSource,
        rd_directory: str,
    ) -> None:
        self._extractor = extractor
        self._correlator = correlator
        self._indexer = indexer
        self._native_repository = native_repository
        self._stored_text = stored_text
        self._rd_directory = Path(rd_directory).resolve()

    def index_document(self, doc_id: str) -> bool:
        record = self._native_repository.for_doc(doc_id)
        if record is None:
            return False
        relative = str(record[1])
        path = (self._rd_directory / relative).resolve()
        if not path.is_relative_to(self._rd_directory):
            raise ValueError("native DWG path escapes rd_directory")
        if not path.is_file():
            return False
        artifact = self._extractor.extract(str(path))
        correlation = self._correlator.correlate_stored(
            artifact, doc_id, self._stored_text
        )
        self._indexer.index(doc_id, artifact, correlation)
        return True
