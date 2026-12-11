"""SQLite scan-event journal/outbox."""

from __future__ import annotations

import asyncio
import threading

from dds_core.application.scan.scan_event_journal import ScanEventJournal
from dds_core.domain.events import ScanProgressUpdated
from dds_core.infrastructure.event_bus import AsyncEventBus
from dds_core.infrastructure.sqlite_scan_event_store import SqliteScanEventStore


def test_store_append_and_cursor(tmp_path) -> None:
    store = SqliteScanEventStore(tmp_path / "events.sqlite")
    try:
        first = store.append("scan.started", {"scan_id": 1})
        second = store.append("scan.progress", {"scan_id": 1, "processed": 2})
        assert second > first

        rows = store.fetch_after(0)
        assert [r[1] for r in rows] == ["scan.started", "scan.progress"]
        assert rows[0][2]["scan_id"] == 1

        later = store.fetch_after(first)
        assert len(later) == 1
        assert later[0][0] == second
        assert store.max_id() == second
    finally:
        store.close()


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


def test_journal_writes_bus_events(tmp_path) -> None:
    async def scenario() -> None:
        bus = AsyncEventBus()
        await bus.start()
        store = SqliteScanEventStore(tmp_path / "events.sqlite")
        journal = ScanEventJournal(bus, store)
        try:
            await journal.start()
            bus.publish(ScanProgressUpdated(scan_id=7, processed_files=3, total_files=9))
            rows = []
            for _ in range(50):
                rows = store.fetch_after(0)
                if rows:
                    break
                await asyncio.sleep(0.02)
            assert rows
            assert rows[0][1] == "scan.progress"
            assert rows[0][2]["scan_id"] == 7
        finally:
            await journal.stop()
            store.close()
            await bus.stop()

    _run_in_thread(scenario())


def test_cleanup_loop_deletes_old_events() -> None:
    class _Store:
        def __init__(self) -> None:
            self.calls = []

        def delete_older_than(self, seconds):
            self.calls.append(seconds)
            return 1

    async def scenario() -> None:
        from dds_web.bootstrap.background import scan_event_cleanup_loop

        store = _Store()
        task = asyncio.create_task(scan_event_cleanup_loop(store, 0.01, 3600))
        await asyncio.sleep(0.04)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        assert store.calls

    _run_in_thread(scenario())


def test_journal_drains_queue_on_stop(tmp_path) -> None:
    async def scenario() -> None:
        bus = AsyncEventBus()
        await bus.start()
        store = SqliteScanEventStore(tmp_path / "events_drain.sqlite")
        journal = ScanEventJournal(bus, store)
        try:
            await journal.start()
            bus.publish(ScanProgressUpdated(scan_id=9, processed_files=1, total_files=2))
            bus.publish(ScanProgressUpdated(scan_id=9, processed_files=2, total_files=2))
            await asyncio.sleep(0.02)
            await journal.stop()
            rows = store.fetch_after(0)
            assert len(rows) >= 1
        finally:
            store.close()
            await bus.stop()

    _run_in_thread(scenario())


def test_journal_stop_drains_preexisting_subscription_queue() -> None:
    import asyncio

    from dds_core.application.scan.scan_event_journal import ScanEventJournal
    from dds_core.domain.events import ScanProgressUpdated

    class _Store:
        def __init__(self):
            self.rows = []

        def append(self, event_type, payload):
            self.rows.append((event_type, payload))

    class _Sub:
        def __init__(self):
            self.queue = asyncio.Queue()
            self.unsubscribed = False

        def unsubscribe(self):
            self.unsubscribed = True

    async def scenario():
        store = _Store()
        journal = object.__new__(ScanEventJournal)
        journal._store = store
        journal._task = None
        journal._subscription = _Sub()
        journal._subscription.queue.put_nowait(ScanProgressUpdated(scan_id=1))
        journal._subscription.queue.put_nowait(ScanProgressUpdated(scan_id=2))
        await journal.stop()
        assert journal._subscription is None
        assert [row[0] for row in store.rows] == ["scan.progress", "scan.progress"]

    asyncio.run(scenario())
