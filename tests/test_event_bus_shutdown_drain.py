"""Shutdown drains queued events before stopping the bus."""

from __future__ import annotations

import asyncio

from dds_core.domain.events import ScanCompleted, ScanProgressUpdated
from dds_core.infrastructure.event_bus import AsyncEventBus


def test_stop_drains_queued_events() -> None:
    async def scenario() -> None:
        bus = AsyncEventBus(max_queue_size=10)
        await bus.start()
        sub = bus.subscribe(max_queue_size=10)
        bus.publish(ScanProgressUpdated(scan_id=1, processed_files=1))
        bus.publish(ScanCompleted(scan_id=1, status="completed"))
        await bus.stop()
        delivered = []
        while not sub.queue.empty():
            delivered.append(await sub.get())
        assert any(isinstance(event, ScanCompleted) for event in delivered)

    asyncio.run(scenario())
