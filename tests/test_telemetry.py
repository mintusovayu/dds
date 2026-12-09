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
