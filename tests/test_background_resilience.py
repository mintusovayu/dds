"""Устойчивость фоновых scan-компонентов к ошибкам БД."""

from __future__ import annotations

import asyncio
import threading

from dds_core.application.scan.scan_event_journal import ScanEventJournal
from dds_core.application.scan.scan_event_relay import ScanEventRelay
from dds_core.domain.events import ScanProgressUpdated
from dds_core.infrastructure.event_bus import AsyncEventBus


def _run(coro):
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


def test_journal_survives_append_error() -> None:
    class _Store:
        def __init__(self) -> None:
            self.calls = 0
            self.events = []

        def append(self, event_type, payload):
            self.calls += 1
            if self.calls == 1:
                raise OSError("temporary")
            self.events.append((event_type, payload))
            return self.calls

    async def scenario() -> None:
        bus = AsyncEventBus()
        await bus.start()
        store = _Store()
        journal = ScanEventJournal(bus, store)
        try:
            await journal.start()
            bus.publish(ScanProgressUpdated(scan_id=1))
            bus.publish(ScanProgressUpdated(scan_id=2))
            for _ in range(50):
                if store.events:
                    break
                await asyncio.sleep(0.02)
            assert store.calls >= 2
            assert store.events
        finally:
            await journal.stop()
            await bus.stop()

    _run(scenario())


def test_relay_survives_fetch_error() -> None:
    class _Store:
        def __init__(self) -> None:
            self.calls = 0
            self.done = False

        def max_id(self):
            return 0

        def fetch_after(self, cursor, limit):
            self.calls += 1
            if self.calls == 1:
                raise OSError("temporary")
            if not self.done:
                self.done = True
                return [(1, "scan.progress", ScanProgressUpdated(scan_id=1).to_dict())]
            return []

    async def scenario() -> None:
        bus = AsyncEventBus()
        await bus.start()
        store = _Store()
        relay = ScanEventRelay(store, bus, interval_seconds=0.01, start_from_end=False)
        subscription = bus.subscribe({"scan.progress"})
        await relay.start()
        try:
            event = await asyncio.wait_for(subscription.get(), timeout=1)
            assert event.event_type == "scan.progress"
            assert store.calls >= 2
        finally:
            await relay.stop()
            subscription.unsubscribe()
            await bus.stop()

    _run(scenario())
