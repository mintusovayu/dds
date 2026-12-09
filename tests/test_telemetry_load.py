"""Telemetry ring under many concurrent consumers."""

from __future__ import annotations

import threading

from dds_core.application.telemetry import TelemetryRing
from dds_core.domain.events import ScanStarted


def test_ring_handles_100_concurrent_readers() -> None:
    ring = TelemetryRing(max_events=5000)
    for index in range(200):
        ring.append(ScanStarted(scan_id=index))
    errors: list[BaseException] = []

    def reader() -> None:
        try:
            for last in (0, 50, 100, 199):
                events, _gap = ring.events_after(last)
                assert all(event["event_id"] > last for event in events)
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=reader) for _ in range(100)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=5)
    assert not errors
    assert not any(thread.is_alive() for thread in threads)
    assert ring.stats()["size"] == 200
