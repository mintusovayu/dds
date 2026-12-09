"""Telemetry envelope and bounded ring."""

from __future__ import annotations

from dds_core.application.telemetry import TelemetryRing
from dds_core.domain.events import DatabaseError, ScanStarted


def test_telemetry_envelope_and_ring() -> None:
    ring = TelemetryRing(max_events=2)
    ring.append(ScanStarted(scan_id=7, correlation_id="c1"))
    ring.append(DatabaseError(correlation_id="c2"))
    events = ring.snapshot()
    assert events[0]["event_type"] == "scan.started"
    assert events[0]["schema_version"] == 1
    assert events[1]["severity"] == "error"
    assert events[0]["payload"]["scan_id"] == 7
    assert ring.stats()["size"] == 2


def test_collector_consumes_events() -> None:
    import asyncio

    from dds_core.application.telemetry import TelemetryCollector

    class _Sub:
        def __init__(self):
            self.queue = asyncio.Queue()

        async def get(self):
            return await self.queue.get()

    class _Bus:
        def __init__(self):
            self.sub = _Sub()

        def subscribe(self, *_args, **_kwargs):
            return self.sub

    async def scenario():
        bus = _Bus()
        ring = TelemetryRing(max_events=2)
        collector = TelemetryCollector(bus, ring)
        task = asyncio.create_task(collector.run())
        await asyncio.sleep(0)
        bus.sub.queue.put_nowait(ScanStarted(scan_id=1))
        await asyncio.sleep(0.01)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        return ring.snapshot()

    assert asyncio.run(scenario())[0]["payload"]["scan_id"] == 1


def test_ring_events_after_and_gap() -> None:
    ring = TelemetryRing(max_events=5)
    for index in range(3):
        ring.append(ScanStarted(scan_id=index))
    events, gap = ring.events_after(0)
    assert len(events) == 3
    assert gap is False
    events, gap = ring.events_after(1)
    assert [item["event_id"] for item in events] == [2, 3]
    assert gap is False
    events, gap = ring.events_after(99)
    assert events == []
    assert gap is False


def test_http_500_is_error_and_dwg_is_error() -> None:
    from dds_core.domain.events import DwgSceneFailed, RequestCompleted

    ring = TelemetryRing()
    ring.append(RequestCompleted(path="/api/dwg", status_code=500))
    ring.append(DwgSceneFailed(doc_id="x", layout="auto", reason="version"))
    events = ring.snapshot()
    assert events[0]["severity"] == "error"
    assert events[1]["severity"] == "error"
