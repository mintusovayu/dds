"""Записи scan_state и чтение проиндексированных документов."""

from __future__ import annotations

from datetime import UTC, datetime

from ...domain.models import DocumentInfo, ScanPhase, ScanProgress
from ...domain.repositories import IScanStateRepository


class ScanRecordService:
    """Инкапсулирует lifecycle записи сканирования."""

    def __init__(self, repository: IScanStateRepository, owner_id: str = "") -> None:
        self._repository = repository
        self._owner_id = owner_id

    def create(self, phase: ScanPhase) -> int:
        started_at = datetime.now(UTC).isoformat()
        return self._repository.create_scan(
            phase.value, started_at, owner_id=self._owner_id
        )

    def complete(self, scan_id: int, progress: ScanProgress) -> None:
        completed_at = datetime.now(UTC).isoformat()
        self._repository.complete_scan(
            scan_id,
            progress.status.value,
            completed_at,
            progress.total_files,
            progress.processed_files,
            progress.current_file,
            progress.error_files,
        )

    def indexed_documents(self) -> list[DocumentInfo]:
        return self._repository.indexed_documents()
