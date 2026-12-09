"""Доставка scan-событий из SQLite в локальную шину worker-а."""

from __future__ import annotations

import asyncio
import contextlib
import logging

from ...domain.event_bus import IEventBus
from ...domain.event_serialization import event_from_dict
from ...domain.scan_event_store import IScanEventStore

_LOGGER = logging.getLogger(__name__)


class ScanEventRelay:
    """Один relay на worker; SSE подписывается на локальную шину."""

    def __init__(
        self,
        store: IScanEventStore,
        bus: IEventBus,
        *,
        interval_seconds: float = 0.15,
        batch_size: int = 100,
        start_from_end: bool = True,
    ) -> None:
        self._store = store
        self._bus = bus
        self._interval = interval_seconds
        self._batch_size = batch_size
        self._cursor = store.max_id() if start_from_end else 0
        self._task: asyncio.Task[None] | None = None

    @property
    def cursor(self) -> int:
        return self._cursor

    async def run_once(self) -> int:
        rows = await asyncio.to_thread(
            self._store.fetch_after,
            self._cursor,
            self._batch_size,
        )
        for event_id, _event_type, payload in rows:
            enriched = dict(payload)
            enriched["event_id"] = event_id
            self._bus.publish(event_from_dict(enriched))
            self._cursor = event_id
        return len(rows)

    async def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._task = asyncio.create_task(self._run())

    async def _run(self) -> None:
        while True:
            try:
                await self.run_once()
            except Exception as exc:
                # Временная ошибка БД/сериализации не должна убивать
                # relay и оставлять SSE без событий до рестарта.
                _LOGGER.warning("scan event relay failed: %s", exc)
            await asyncio.sleep(self._interval)

    async def stop(self) -> None:
        task = self._task
        self._task = None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
