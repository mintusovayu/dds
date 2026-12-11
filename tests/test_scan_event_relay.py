"""Relay SQLite scan-events → локальная шина."""

from __future__ import annotations

import asyncio
import threading

from dds_core.application.scan.scan_event_relay import ScanEventRelay
from dds_core.domain.events import ScanProgressUpdated
from dds_core.infrastructure.event_bus import AsyncEventBus
from dds_core.infrastructure.sqlite_scan_event_store import SqliteScanEventStore


def _run_in_thread(coro):
    box: dict[str, object] = {}

    def runner() -> None:
        try:
            box["value"] = asyncio.run(coro)
        except BaseException as exc:
            box["error"] = exc

    thread = threading.Thread(target=runner)
    thread.start()
    thread.join()
    if "error" in box:
        raise box["error"]  # type: ignore[misc]
    return box.get("value")


def test_relay_publishes_events_in_order(tmp_path) -> None:
    async def scenario() -> None:
        store = SqliteScanEventStore(tmp_path / "events.sqlite")
        bus = AsyncEventBus()
        await bus.start()
        relay = ScanEventRelay(store, bus, interval_seconds=0.01, start_from_end=False)
        try:
            store.append("scan.started", {"scan_id": 1})
            store.append(
                "scan.progress",
                ScanProgressUpdated(
                    scan_id=1,
                    processed_files=5,
                    total_files=10,
                ).to_dict(),
            )
            subscription = bus.subscribe({"scan.progress"})
            assert await relay.run_once() == 2
            event = await asyncio.wait_for(subscription.get(), timeout=1)
            assert event.event_type == "scan.progress"
            assert event.scan_id == 1
            assert event.processed_files == 5
            subscription.unsubscribe()
        finally:
            store.close()
            await bus.stop()

    _run_in_thread(scenario())
