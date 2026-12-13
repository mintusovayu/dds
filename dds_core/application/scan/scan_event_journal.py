"""Запись событий шины в общий scan-event журнал."""

from __future__ import annotations

import asyncio
import contextlib
import logging

from ...domain.event_bus import IEventBus
from ...domain.scan_event_store import IScanEventStore

_LOGGER = logging.getLogger(__name__)

SCAN_EVENT_TYPES = frozenset(
    {
        "scan.started",
        "scan.progress",
        "scan.completed",
        "scan.cancel_requested",
        "scan.cancelled",
        "scan.secondary.started",
        "scan.secondary.progress",
        "scan.secondary.completed",
        "scan.finalization.started",
        "scan.finalization.progress",
        "scan.finalization.completed",
        "scan.finalization.warning",
        "file.processing_failed",
        "pdf.no_text_layer",
        "background_task.failed",
        "db.error",
        "db.query_slow",
        "operation.timed_out",
        "module.error",
    }
)


class ScanEventJournal:
    """Подписывается на шину и пишет события в append-only store."""

    def __init__(
        self,
        bus: IEventBus,
        store: IScanEventStore,
        *,
        max_queue_size: int = 1000,
    ) -> None:
        self._bus = bus
        self._store = store
        self._max_queue_size = max_queue_size
        self._task: asyncio.Task[None] | None = None
        self._subscription = None

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    async def start(self) -> None:
        if self.running:
            return
        self._subscription = self._bus.subscribe(
            event_types=set(SCAN_EVENT_TYPES),
            max_queue_size=self._max_queue_size,
        )
        self._task = asyncio.create_task(self._run())

    async def _run(self) -> None:
        subscription = self._subscription
        if subscription is None:
            return
        while True:
            event = await subscription.get()
            try:
                await asyncio.to_thread(
                    self._store.append,
                    event.event_type,
                    event.to_dict(),
                )
            except Exception as exc:
                # Ошибка записи одного события не должна останавливать
                # журнал для всех последующих scan-событий.
                _LOGGER.warning("scan event journal append failed: %s", exc)

    async def stop(self) -> None:
        subscription = self._subscription
        self._subscription = None
        if subscription is not None:
            subscription.unsubscribe()
        task = self._task
        self._task = None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        if subscription is not None:
            while not subscription.queue.empty():
                try:
                    event = subscription.queue.get_nowait()
                except asyncio.QueueEmpty:
                    break
                try:
                    await asyncio.to_thread(
                        self._store.append,
                        event.event_type,
                        event.to_dict(),
                    )
                except Exception as exc:
                    _LOGGER.warning("scan event journal drain failed: %s", exc)
