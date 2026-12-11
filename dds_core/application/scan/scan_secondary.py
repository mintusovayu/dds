"""Ownership and caching for the secondary scan phase."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

from ...domain.event_bus import IEventBus
from ...domain.maintenance import IEditableFileService
from ...domain.modules import IModuleLifecycle
from ...domain.relations import IDocumentRelationService
from ...domain.repositories import IScanStateRepository
from ...domain.scanning import ISecondaryLease
from ..document_metadata_service import DocumentMetadataService
from ..secondary_scan_service import SecondaryScanResult, SecondaryScanService
from .scan_records import ScanRecordService


class SecondaryScanCoordinator:
    """Serialize secondary runs and cache the expensive recovery check."""

    def __init__(
        self,
        *,
        records: ScanRecordService,
        state_repository: IScanStateRepository,
        metadata_service: DocumentMetadataService | None,
        relation_service: IDocumentRelationService | None,
        native_service: IEditableFileService | None,
        module_lifecycle: IModuleLifecycle,
        event_bus: IEventBus,
        cancel_check: Callable[[], bool] | None,
    ) -> None:
        self._records = records
        self._state_repository = state_repository
        self._metadata_service = metadata_service
        self._relation_service = relation_service
        self._native_service = native_service
        self._module_lifecycle = module_lifecycle
        self._event_bus = event_bus
        self._cancel_check = cancel_check
        self._service: SecondaryScanService | None = None
        self._lock = threading.Lock()
        self._lease: ISecondaryLease | None = None
        self._required_lock = threading.Lock()
        self._required_at = 0.0
        self._required_value = False
        self._active = False

    @property
    def scan_service(self) -> SecondaryScanService:
        return self._ensure_service()

    @property
    def required_lock(self) -> threading.Lock:
        return self._required_lock

    @property
    def required_at(self) -> float:
        return self._required_at

    @required_at.setter
    def required_at(self, value: float) -> None:
        self._required_at = value

    @property
    def required_value(self) -> bool:
        return self._required_value

    @required_value.setter
    def required_value(self, value: bool) -> None:
        self._required_value = value

    def _ensure_service(self) -> SecondaryScanService:
        if self._service is None:
            self._service = SecondaryScanService(
                records=self._records,
                state_repository=self._state_repository,
                metadata_service=self._metadata_service,
                relation_service=self._relation_service,
                native_service=self._native_service,
                module_lifecycle=self._module_lifecycle,
                event_bus=self._event_bus,
                cancel_check=self._cancel_check,
            )
        return self._service

    def required(self) -> bool:
        now = time.monotonic()
        with self._required_lock:
            if now - self._required_at < 5.0:
                return self._required_value
            value = self._ensure_service().required()
            self._required_value = value
            self._required_at = time.monotonic()
            return value

    def invalidate_required(self) -> None:
        with self._required_lock:
            self._required_at = 0.0

    def set_lease(self, lease: ISecondaryLease | None) -> None:
        self._lease = lease

    def is_active(self) -> bool:
        return self._active

    def run(self, correlation_id: str, rd_directory: str) -> SecondaryScanResult:
        with self._lock:
            if self._lease is not None and not self._lease.acquire():
                return SecondaryScanResult(
                    scan_id=0, correlation_id=correlation_id, module_results={}
                )
            self._active = True
            try:
                self.invalidate_required()
                result = self._ensure_service().run(correlation_id, rd_directory)
                self.invalidate_required()
                return result
            finally:
                self._active = False
                if self._lease is not None:
                    self._lease.release()
