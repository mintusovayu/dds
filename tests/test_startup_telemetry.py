"""Startup migration/backup telemetry."""

from __future__ import annotations

from pathlib import Path

from dds_web.bootstrap.startup_telemetry import read_startup_events, record_startup_event


def test_startup_event_roundtrip(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "startup.jsonl"
    monkeypatch.setenv("DDS_STARTUP_TELEMETRY_FILE", str(path))
    record_startup_event("migration.completed", schema_after=34, duration_ms=1.2)
    payload = read_startup_events()
    assert payload["available"] is True
    assert payload["events"][0]["schema_after"] == 34
