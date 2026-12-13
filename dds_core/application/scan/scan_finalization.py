"""Finalization side effects of a primary scan.

This service owns post-scan index maintenance and terminal events. The
orchestrator keeps thin compatibility delegates for its existing unit tests.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import time
from collections.abc import Callable
from concurrent.futures import Executor

from ...domain import config
from ...domain.documents import ITextIndexer
from ...domain.event_bus import IEventBus
from ...domain.events import (
    ScanCancelled,
    ScanCompleted,
    ScanFinalizationCompleted,
    ScanFinalizationProgress,
    ScanFinalizationStarted,
    ScanFinalizationWarning,
    ScanProgressUpdated,
)
from ...domain.models import ScanPhase, ScanProgress, ScanStatus
from ...domain.repositories import IIdentifierIndexer
from ...domain.scanning import IScannedPipeline
from ..async_utils import run_blocking_in_executor

_logger = logging.getLogger(__name__)


class ScanFinalizationService:
    """Remove missing docs, rebuild indexes and publish terminal events."""

    def __init__(
        self,
        *,
        event_bus: IEventBus,
        scan_executor: Executor | None,
        indexer: ITextIndexer | None = None,
        identifier_indexer: IIdentifierIndexer | None = None,
        suggestion_terms_rebuild: Callable[[], int] | None = None,
        tag_index_rebuild: Callable[[], int] | None = None,
        cancel_requested: Callable[[], bool] | None = None,
        set_last_progress: Callable[[ScanProgress], None] | None = None,
    ) -> None:
        self._event_bus = event_bus
        self._scan_executor = scan_executor
        self._indexer = indexer
        self._identifier_indexer = identifier_indexer
        self._suggestion_terms_rebuild = suggestion_terms_rebuild
        self._tag_index_rebuild = tag_index_rebuild
        self._cancel_requested = cancel_requested or (lambda: False)
        self._set_last_progress = set_last_progress or (lambda _progress: None)
        self._terminal_published: set[tuple[int, str]] = set()

    def publish_finalization_started(self, correlation_id: str, scan_id: int) -> None:
        self._event_bus.publish(
            ScanFinalizationStarted(
                correlation_id=correlation_id,
                source="ScanFinalization",
                stage="finalizing",
                scan_id=scan_id,
            )
        )

    def publish_finalization_progress(
        self,
        correlation_id: str,
        scan_id: int,
        stage: str,
        processed: int,
        total: int,
        elapsed_seconds: float = 0.0,
    ) -> None:
        self._event_bus.publish(
            ScanFinalizationProgress(
                correlation_id=correlation_id,
                source="ScanFinalization",
                stage=stage,
                scan_id=scan_id,
                processed=processed,
                total=total,
                elapsed_seconds=elapsed_seconds,
            )
        )

    def publish_finalization_completed(
        self, correlation_id: str, scan_id: int, elapsed_seconds: float, status: str
    ) -> None:
        self._event_bus.publish(
            ScanFinalizationCompleted(
                correlation_id=correlation_id,
                source="ScanFinalization",
                stage="finalizing",
                scan_id=scan_id,
                elapsed_seconds=elapsed_seconds,
                status=status,
            )
        )

    async def remove_missing_documents(
        self, pipeline: IScannedPipeline, progress: ScanProgress
    ) -> None:
        if not (
            config.SCAN_REMOVE_MISSING_DOCUMENTS
            and progress.status == ScanStatus.COMPLETED
            and progress.total_files > 0
        ):
            return
        if self._indexer is None:
            return
        if self._cancel_requested():
            progress.status = ScanStatus.INTERRUPTED
            progress.stage = "cancelled"
            return
        try:
            removed, skipped = await run_blocking_in_executor(
                self._scan_executor,
                self._indexer.remove_missing_documents,
                pipeline.scanned_paths,
            )
            if removed:
                _logger.info("Удалено документов, чьих файлов нет в каталоге: %d", removed)
            if skipped:
                _logger.warning(
                    "Автоматическая очистка пропущена: исчезло %d документов "
                    "(слишком большая доля); требуется ручная диагностика.",
                    skipped,
                )
        except Exception as e:
            _logger.warning(
                "Не удалось удалить документы, отсутствующие в каталоге: %s",
                e,
            )

    async def rebuild_identifier_index(
        self,
        progress: ScanProgress,
        *,
        scan_started_at: str,
        correlation_id: str,
        scan_id: int,
    ) -> None:
        identifier_indexer = self._identifier_indexer
        final_status = progress.status
        if identifier_indexer is None or final_status not in (
            ScanStatus.COMPLETED,
            ScanStatus.COMPLETED_WITH_ERRORS,
        ):
            return
        if self._cancel_requested():
            progress.status = ScanStatus.INTERRUPTED
            progress.stage = "cancelled"
            return
        progress.status = ScanStatus.RUNNING
        progress.stage = "finalizing"
        self._set_last_progress(progress)
        self._event_bus.publish(
            ScanProgressUpdated(
                correlation_id=correlation_id,
                source="ScanOrchestrator",
                stage="finalizing",
                scan_id=scan_id,
                phase=progress.phase.value,
                processed_files=progress.processed_files,
                total_files=progress.total_files,
                current_file="",
                status=ScanStatus.RUNNING.value,
                indexed_files=progress.indexed_files,
                duplicate_files=progress.duplicate_files,
                skipped_files=progress.skipped_files,
                error_files=progress.error_files,
                elapsed_seconds=progress.elapsed_seconds,
                rate_files_per_second=progress.rate_files_per_second,
                eta_seconds=progress.eta_seconds,
            )
        )
        last_emit = [0.0]

        def on_identifier_progress(done: int, total: int) -> None:
            now = time.monotonic()
            if done < total and now - last_emit[0] < 5.0:
                return
            last_emit[0] = now
            self.publish_finalization_progress(
                correlation_id,
                scan_id,
                "identifier_index",
                done,
                total,
            )

        supports_progress = False
        try:
            supports_progress = (
                "progress" in inspect.signature(identifier_indexer.rebuild_changed_since).parameters
            )
        except (TypeError, ValueError):
            pass
        try:
            if supports_progress:
                await run_blocking_in_executor(
                    self._scan_executor,
                    identifier_indexer.rebuild_changed_since,
                    scan_started_at,
                    on_identifier_progress,
                )
            else:
                await run_blocking_in_executor(
                    self._scan_executor,
                    identifier_indexer.rebuild_changed_since,
                    scan_started_at,
                )
        except Exception as e:
            _logger.warning("Не удалось перестроить identifier-индекс: %s", e)
        if self._cancel_requested():
            progress.status = ScanStatus.INTERRUPTED
            progress.stage = "cancelled"
            return
        progress.status = final_status
        progress.stage = "done"

    def publish_completed(self, correlation_id: str, scan_id: int, progress: ScanProgress) -> None:
        key = (scan_id, "completed")
        if key in self._terminal_published:
            return
        self._terminal_published.add(key)
        self._event_bus.publish(
            ScanCompleted(
                correlation_id=correlation_id,
                source="ScanOrchestrator",
                stage="primary_scan",
                scan_id=scan_id,
                phase=ScanPhase.PRIMARY.value,
                status=progress.status.value,
                processed_files=progress.processed_files,
                total_files=progress.total_files,
                indexed_files=progress.indexed_files,
                duplicate_files=progress.duplicate_files,
                skipped_files=progress.skipped_files,
                error_files=progress.error_files,
                elapsed_seconds=progress.elapsed_seconds,
            )
        )
        if self._suggestion_terms_rebuild and progress.indexed_files > 0:
            try:
                asyncio.get_running_loop().run_in_executor(None, self._rebuild_suggestion_terms)
            except RuntimeError:
                self._rebuild_suggestion_terms()
        if self._tag_index_rebuild and progress.indexed_files > 0:
            try:
                asyncio.get_running_loop().run_in_executor(
                    None, self._rebuild_tag_index, correlation_id, scan_id
                )
            except RuntimeError:
                self._rebuild_tag_index(correlation_id, scan_id)

    def publish_cancelled(self, correlation_id: str, scan_id: int) -> None:
        key = (scan_id, "cancelled")
        if key in self._terminal_published:
            return
        self._terminal_published.add(key)
        self._event_bus.publish(
            ScanCancelled(
                correlation_id=correlation_id,
                source="ScanOrchestrator",
                stage="primary_scan",
                scan_id=scan_id,
            )
        )

    def _rebuild_tag_index(self, correlation_id: str = "", scan_id: int = 0) -> None:
        callback = self._tag_index_rebuild
        if callback is None:
            return
        try:
            callback()
        except Exception as exc:  # pragma: no cover - defensive
            _logger.warning("Не удалось перестроить индекс тегов: %s", exc)
            self._event_bus.publish(
                ScanFinalizationWarning(
                    correlation_id=correlation_id,
                    source="ScanFinalization",
                    stage="tag_index",
                    scan_id=scan_id,
                    message=f"tag index failed: {exc}",
                )
            )

    def _rebuild_suggestion_terms(self) -> None:
        callback = self._suggestion_terms_rebuild
        if callback is None:
            return
        try:
            callback()
        except Exception as exc:  # pragma: no cover - defensive
            _logger.warning("Не удалось перестроить словарь подсказок: %s", exc)
