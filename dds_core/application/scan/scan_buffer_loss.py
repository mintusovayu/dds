"""Обработка потери несохранённых планов индексации."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable

from ...domain.index_plan import DocumentIndexPlan
from ...domain.models import ScanStatus
from ..progress_tracker import ScanProgressTracker
from .scan_accounting import ScanAccounting


class BufferLossHandler:
    """Логирует и учитывает потерю планов при flush."""

    def __init__(
        self,
        tracker: ScanProgressTracker,
        accounting: ScanAccounting,
        cancel_event_getter: Callable[[], asyncio.Event | None],
    ) -> None:
        self._tracker = tracker
        self._accounting = accounting
        self._cancel_event_getter = cancel_event_getter
        self._logger = logging.getLogger("dds.scan_pipeline")

    def log_loss(self, count: int, reason: str) -> None:
        self._logger.warning(
            "Потеряно %d планов при финальном flush (причина: %s)",
            count,
            reason,
        )

    async def handle(
        self,
        plans: list[DocumentIndexPlan],
        reason: str,
        duration_ms: float = 0.0,
    ) -> None:
        count = len(plans)
        self._logger.error(
            "Потеряно %d планов при flush (причина: %s, duration_ms=%.1f); "
            "планы учтены как ошибочные, сканирование остановлено (ERROR).",
            count,
            reason,
            duration_ms,
        )
        self._accounting.write_failed += count
        self._tracker.record_extract_result(0, count)
        self._tracker.set_status(ScanStatus.ERROR)
        cancel_event = self._cancel_event_getter()
        if cancel_event is not None:
            cancel_event.set()
