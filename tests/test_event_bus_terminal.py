"""Terminal scan events must survive queue overflow."""

from __future__ import annotations

import asyncio

from dds_core.domain.events import ScanCompleted, ScanProgressUpdated
from dds_core.infrastructure.event_bus import AsyncEventBus


def test_terminal_event_is_not_dropped_when_subscriber_is_full() -> None:
    async def scenario() -> None:
        bus = AsyncEventBus(max_queue_size=1)
        await bus.start()
        sub = bus.subscribe(max_queue_size=1)
        try:
            for index in range(10):
                bus.publish(ScanProgressUpdated(scan_id=1, processed_files=index))
            bus.publish(ScanCompleted(scan_id=1, status="completed"))
            await asyncio.sleep(0.1)
            events = []
            while not sub.queue.empty():
                events.append(await sub.get())
            assert any(isinstance(event, ScanCompleted) for event in events)
        finally:
            sub.unsubscribe()
            await bus.stop()

    asyncio.run(scenario())
