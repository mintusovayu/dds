"""Subscriber overflow produces an explicit gap event."""

from __future__ import annotations

import asyncio

from dds_core.domain.events import EventStreamGap, ScanProgressUpdated
from dds_core.infrastructure.event_bus import AsyncEventBus


def test_subscriber_overflow_emits_gap() -> None:
    async def scenario() -> None:
        bus = AsyncEventBus(max_queue_size=50)
        await bus.start()
        sub = bus.subscribe({"scan.progress", "event.gap"}, max_queue_size=1)
        try:
            bus.publish(ScanProgressUpdated())
            await asyncio.sleep(0.02)
            bus.publish(ScanProgressUpdated())
            await asyncio.sleep(0.02)
            received = []
            while not sub.queue.empty():
                received.append(sub.queue.get_nowait())
            assert any(isinstance(event, EventStreamGap) for event in received)
            assert sub.dropped_events == 0
        finally:
            sub.unsubscribe()
            await bus.stop()

    asyncio.run(scenario())


def test_gap_does_not_displace_queued_terminal() -> None:
    async def scenario() -> None:
        from dds_core.domain.events import ScanCompleted

        bus = AsyncEventBus(max_queue_size=50)
        await bus.start()
        sub = bus.subscribe({"scan.progress", "scan.completed", "event.gap"}, max_queue_size=1)
        try:
            terminal = ScanCompleted(scan_id=5)
            sub.queue.put_nowait(terminal)
            bus.publish(ScanProgressUpdated(scan_id=5))
            await asyncio.sleep(0.02)
            queued = sub.queue.get_nowait()
            assert queued.event_type == "scan.completed"
        finally:
            sub.unsubscribe()
            await bus.stop()

    asyncio.run(scenario())


def test_queue_stats_exposes_gap_counter() -> None:
    async def scenario() -> None:
        bus = AsyncEventBus(max_queue_size=50)
        await bus.start()
        sub = bus.subscribe({"scan.progress", "event.gap"}, max_queue_size=1)
        try:
            bus.publish(ScanProgressUpdated())
            await asyncio.sleep(0.02)
            bus.publish(ScanProgressUpdated())
            await asyncio.sleep(0.02)
            stats = bus.get_queue_stats()
            assert stats["subscriber_gap_total"] >= 1
        finally:
            sub.unsubscribe()
            await bus.stop()

    asyncio.run(scenario())
