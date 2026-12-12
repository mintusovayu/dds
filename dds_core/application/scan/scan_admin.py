"""Administrative/status queries around a scan orchestrator."""

from __future__ import annotations

from ...domain.documents import ITextIndexer
from ...domain.models import IndexStatus
from ...domain.repositories import IScanStateRepository
from ...domain.scan_event_store import IScanEventStore
from ..index_status_service import IndexStatusService
from .scan_status_service import ScanStatusService


class ScanAdminService:
    """Read-only status, index refresh and document removal facade."""

    def __init__(
        self,
        *,
        scan_status_service: ScanStatusService,
        index_status_service: IndexStatusService,
        scan_state_repository: IScanStateRepository,
        indexer: ITextIndexer,
    ) -> None:
        self._scan_status = scan_status_service
        self._index_status = index_status_service
        self._scan_state_repository = scan_state_repository
        self._indexer = indexer

    def set_scan_event_store(self, store: IScanEventStore | None) -> None:
        self._scan_status.set_event_store(store)

    def reset_stale_running_scans(self) -> None:
        self._scan_status.reset_stale()

    def get_document_count(self) -> int:
        return self._scan_state_repository.document_count()

    def is_index_refreshing(self) -> bool:
        return self._index_status.is_refreshing()

    def get_cached_index_status(self, rd_directory: str) -> IndexStatus:
        return self._index_status.get_cached_index_status(rd_directory)

    def refresh_index_status(self, rd_directory: str, force: bool = False) -> IndexStatus:
        return self._index_status.refresh_index_status(rd_directory, force=force)

    def remove_document(self, doc_id: str) -> None:
        self._indexer.remove_document(doc_id)
