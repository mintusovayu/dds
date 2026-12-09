"""Финальная политика статуса сканирования."""

from __future__ import annotations

import logging
from asyncio import Event

from ...domain.models import ScanStatus
from ..progress_tracker import ScanProgressTracker


class ScanFinalizer:
    """Преобразует RUNNING в терминальный статус и публикует done."""

    def __init__(self, tracker: ScanProgressTracker) -> None:
        self._tracker = tracker
        self._logger = logging.getLogger("dds.scan_pipeline")

    def finish(self, scan_id: int, cancel_event: Event | None) -> None:
        if self._tracker.get_status() == ScanStatus.RUNNING:
            if cancel_event is not None and cancel_event.is_set():
                self._tracker.set_status(ScanStatus.INTERRUPTED)
            else:
                progress = self._tracker.get_progress()
                if progress.processed_files != progress.total_files:
                    self._logger.error(
                        "Инвариант прогресса нарушен: processed=%d, total=%d; "
                        "сканирование помечено как ERROR.",
                        progress.processed_files,
                        progress.total_files,
                    )
                    self._tracker.set_status(ScanStatus.ERROR)
                elif progress.error_files > 0:
                    self._tracker.set_status(ScanStatus.COMPLETED_WITH_ERRORS)
                else:
                    self._tracker.set_status(ScanStatus.COMPLETED)
        self._tracker.set_stage("done")
        self._tracker.publish_throttled(scan_id, "done", force=True)
