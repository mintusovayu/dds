"""Вторичная фаза: метаданные, связи, native и модули."""

from __future__ import annotations

import inspect
import logging
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..domain.event_bus import IEventBus
from ..domain.events import (
    BackgroundTaskFailed,
    ScanSecondaryCompleted,
    ScanSecondaryProgressUpdated,
    ScanSecondaryStarted,
)
from ..domain.maintenance import IEditableFileService
from ..domain.models import ScanPhase, ScanProgress, ScanStatus
from ..domain.modules import IModuleLifecycle
from ..domain.relations import IDocumentRelationService
from ..domain.repositories import IScanStateRepository
from .document_metadata_service import DocumentMetadataService

if TYPE_CHECKING:
    from .scan.scan_records import ScanRecordService

_logger = logging.getLogger("dds.scan_orchestrator")


def _supports_on_progress(func: Callable[..., object]) -> bool:
    """Проверяет, принимает ли callable on_progress (совместимость с fake)."""
    try:
        signature = inspect.signature(func)
    except (TypeError, ValueError):
        return False
    return "on_progress" in signature.parameters or any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in signature.parameters.values()
    )


@dataclass(frozen=True)
class SecondaryScanResult:
    scan_id: int
    correlation_id: str
    module_results: dict[str, int]


class SecondaryScanService:
    """Выполняет вторичную фазу и фиксирует её scan_state."""

    def __init__(
        self,
        records: ScanRecordService,
        state_repository: IScanStateRepository,
        metadata_service: DocumentMetadataService | None,
        relation_service: IDocumentRelationService | None,
        native_service: IEditableFileService | None,
        module_lifecycle: IModuleLifecycle,
        event_bus: IEventBus,
        on_completed: Callable[[], None] | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> None:
        self._records = records
        self._state_repository = state_repository
        self._metadata_service = metadata_service
        self._relation_service = relation_service
        self._native_service = native_service
        self._module_lifecycle = module_lifecycle
        self._event_bus = event_bus
        self._on_completed = on_completed
        self._cancel_check = cancel_check

    def required(self) -> bool:
        if not self._state_repository.has_documents():
            return False

        # Завершённая secondary-фаза — самый дешёвый и достаточный
        # признак: новые документы появляются только после primary,
        # которая создаёт новую запись scan_state. Не выполняем
        # anti-join по 154k документов на каждый polling /scan/status.
        last = self._state_repository.last_scan_state()
        if last is not None:
            phase = str(last[1])
            status = str(last[2])
            if phase == ScanPhase.SECONDARY.value and status == ScanStatus.COMPLETED.value:
                return False
            if phase == ScanPhase.SECONDARY.value and status != ScanStatus.COMPLETED.value:
                return True

        if self._metadata_service is not None and self._metadata_service.has_pending_documents():
            return True
        return self._relation_service is not None and self._relation_service.has_pending_documents()

    def _cancelled(self, scan_id: int, correlation_id: str) -> SecondaryScanResult:
        self._event_bus.publish(
            ScanSecondaryCompleted(
                correlation_id=correlation_id,
                source="ScanOrchestrator",
                stage="secondary_scan",
                scan_id=scan_id,
                status=ScanStatus.INTERRUPTED.value,
                processed_documents=0,
                total_documents=0,
                errors=0,
            )
        )
        return SecondaryScanResult(scan_id, correlation_id, {})

    def run(
        self,
        correlation_id: str,
        rd_directory: str,
    ) -> SecondaryScanResult:
        documents = self._records.indexed_documents()
        total_documents = len(documents)
        secondary_scan_id = self._records.create(ScanPhase.SECONDARY)
        heartbeat_stop = threading.Event()

        def _heartbeat() -> None:
            touch = getattr(self._state_repository, "touch_scan", None)
            if not callable(touch):
                return
            while not heartbeat_stop.wait(15.0):
                try:
                    from datetime import UTC, datetime

                    touch(secondary_scan_id, datetime.now(UTC).isoformat())
                except Exception:
                    return

        heartbeat_thread = threading.Thread(
            target=_heartbeat, name="dds-secondary-heartbeat", daemon=True
        )
        heartbeat_thread.start()
        correlation_id = correlation_id or str(uuid.uuid4())
        processed_metadata = 0
        secondary_errors = 0
        secondary_status = ScanStatus.COMPLETED
        completion_published = False
        try:
            self._event_bus.publish(
                ScanSecondaryStarted(
                    correlation_id=correlation_id,
                    source="ScanOrchestrator",
                    stage="secondary_scan",
                    scan_id=secondary_scan_id,
                    rd_directory=rd_directory or "",
                )
            )
            self._event_bus.publish(
                ScanSecondaryProgressUpdated(
                    correlation_id=correlation_id,
                    source="ScanOrchestrator",
                    stage="metadata_update",
                    scan_id=secondary_scan_id,
                    processed_documents=0,
                    total_documents=total_documents,
                    module_name="",
                    progress_percent=0.0,
                )
            )

            last_progress: dict[str, tuple[float, int]] = {}

            def emit_progress(
                stage: str,
                processed: int,
                module_name: str = "",
                total: int | None = None,
            ) -> None:
                limit = total_documents if total is None else max(0, int(total))
                bounded = max(0, min(processed, limit))
                key = f"{stage}:{module_name}"
                now = time.monotonic()
                previous = last_progress.get(key)
                is_final = bounded in (0, limit)
                if (
                    previous is not None
                    and not is_final
                    and previous[1] != 0
                    and now - previous[0] < 1.0
                ):
                    return
                last_progress[key] = (now, bounded)
                self._event_bus.publish(
                    ScanSecondaryProgressUpdated(
                        correlation_id=correlation_id,
                        source="ScanOrchestrator",
                        stage=stage,
                        scan_id=secondary_scan_id,
                        processed_documents=bounded,
                        total_documents=limit,
                        module_name=module_name,
                        progress_percent=(bounded / limit * 100) if limit > 0 else 0.0,
                    )
                )

            if self._cancel_check is not None and self._cancel_check():
                secondary_status = ScanStatus.INTERRUPTED
                return self._cancelled(secondary_scan_id, correlation_id)

            if self._metadata_service is not None:
                processed_metadata = self._metadata_service.update_all_documents() or 0
                emit_progress("metadata_update", processed_metadata)

            if self._cancel_check is not None and self._cancel_check():
                secondary_status = ScanStatus.INTERRUPTED
                return self._cancelled(secondary_scan_id, correlation_id)

            if self._relation_service is not None:
                # Повторный secondary не должен каждый раз полностью
                # перестраивать 150k+ связей. Если все валидные документы
                # уже имеют member-запись — работа завершена.
                pending_check = getattr(self._relation_service, "has_pending_documents", None)
                needs_rebuild = True
                if callable(pending_check):
                    try:
                        needs_rebuild = bool(pending_check())
                    except Exception:
                        needs_rebuild = True
                if not needs_rebuild:
                    emit_progress("document_relations", total_documents)
                else:
                    emit_progress("document_relations", 0)

                    def relation_progress(processed: int, total: int) -> None:
                        emit_progress("document_relations", processed, total=total)

                    try:
                        if _supports_on_progress(self._relation_service.rebuild):
                            self._relation_service.rebuild(on_progress=relation_progress)
                        else:
                            self._relation_service.rebuild()
                        emit_progress("document_relations", total_documents)
                    except Exception as exc:
                        secondary_errors += 1
                        secondary_status = ScanStatus.COMPLETED_WITH_ERRORS
                        self._event_bus.publish(
                            BackgroundTaskFailed(
                                correlation_id=correlation_id,
                                source="ScanOrchestrator",
                                stage="document_relations",
                                task="document_relations",
                                error_type=type(exc).__name__,
                                error_message=str(exc),
                                traceback="",
                            )
                        )

            if self._cancel_check is not None and self._cancel_check():
                secondary_status = ScanStatus.INTERRUPTED
                return self._cancelled(secondary_scan_id, correlation_id)

            if self._native_service is not None:
                emit_progress("native_files", 0)

                def native_progress(processed: int, total: int) -> None:
                    emit_progress("native_files", processed, total=total)

                try:
                    if _supports_on_progress(self._native_service.rebuild):
                        native_stats = self._native_service.rebuild(on_progress=native_progress)
                    else:
                        native_stats = self._native_service.rebuild()
                    emit_progress("native_files", total_documents)
                    _logger.info(
                        "Native-копии: найдено=%d, сопоставлено=%d",
                        native_stats.get("native", 0),
                        native_stats.get("matched", 0),
                    )
                except Exception as exc:
                    secondary_errors += 1
                    secondary_status = ScanStatus.COMPLETED_WITH_ERRORS
                    self._event_bus.publish(
                        BackgroundTaskFailed(
                            correlation_id=correlation_id,
                            source="ScanOrchestrator",
                            stage="native_files",
                            task="native_files",
                            error_type=type(exc).__name__,
                            error_message=str(exc),
                            traceback="",
                        )
                    )

            self._event_bus.publish(
                ScanSecondaryProgressUpdated(
                    correlation_id=correlation_id,
                    source="ScanOrchestrator",
                    stage="metadata_update",
                    scan_id=secondary_scan_id,
                    processed_documents=processed_metadata,
                    total_documents=total_documents,
                    module_name="",
                    progress_percent=(
                        (processed_metadata / total_documents * 100) if total_documents > 0 else 0.0
                    ),
                )
            )

            if self._cancel_check is not None and self._cancel_check():
                secondary_status = ScanStatus.INTERRUPTED
                return self._cancelled(secondary_scan_id, correlation_id)

            if not documents:
                module_results: dict[str, int] = {}
            else:

                def on_module_progress(
                    module_name: str,
                    processed: int,
                    total: int,
                    current_doc_id: str | None,
                ) -> None:
                    _ = current_doc_id
                    self._event_bus.publish(
                        ScanSecondaryProgressUpdated(
                            correlation_id=correlation_id,
                            source="ScanOrchestrator",
                            stage="modules",
                            scan_id=secondary_scan_id,
                            processed_documents=processed,
                            total_documents=total,
                            module_name=module_name,
                            progress_percent=((processed / total * 100) if total > 0 else 0.0),
                        )
                    )

                module_results = self._module_lifecycle.run_secondary_scans(
                    documents, on_progress=on_module_progress
                )

            self._event_bus.publish(
                ScanSecondaryCompleted(
                    correlation_id=correlation_id,
                    source="ScanOrchestrator",
                    stage="secondary_scan",
                    scan_id=secondary_scan_id,
                    status=secondary_status.value,
                    processed_documents=total_documents,
                    total_documents=total_documents,
                    errors=secondary_errors,
                )
            )
            completion_published = True
            if self._on_completed is not None:
                try:
                    self._on_completed()
                except Exception as exc:  # pragma: no cover - defensive
                    _logger.warning("Не удалось обновить контекст подсказок: %s", exc)
            return SecondaryScanResult(secondary_scan_id, correlation_id, module_results)
        except Exception:
            secondary_status = ScanStatus.ERROR
            secondary_errors = max(1, secondary_errors)
            if not completion_published:
                self._event_bus.publish(
                    ScanSecondaryCompleted(
                        correlation_id=correlation_id,
                        source="ScanOrchestrator",
                        stage="secondary_scan",
                        scan_id=secondary_scan_id,
                        status=secondary_status.value,
                        processed_documents=processed_metadata,
                        total_documents=total_documents,
                        errors=secondary_errors,
                    )
                )
                completion_published = True
            raise
        finally:
            heartbeat_stop.set()
            heartbeat_thread.join(timeout=1.0)
            self._records.complete(
                secondary_scan_id,
                ScanProgress(
                    phase=ScanPhase.SECONDARY,
                    status=secondary_status,
                    total_files=total_documents,
                    processed_files=processed_metadata,
                    error_files=secondary_errors,
                ),
            )
