"""Render-worker telemetry file."""

from __future__ import annotations

from pathlib import Path

from dds_web.bootstrap.render_worker import record_render_event
from dds_web.render_telemetry import read_render_events


def test_render_event_roundtrip(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "render.jsonl"
    monkeypatch.setenv("DDS_RENDER_TELEMETRY_FILE", str(path))
    record_render_event(str(path), {"event_type": "render.completed", "bytes": 42})
    payload = read_render_events()
    assert payload["available"] is True
    assert payload["events"][0]["bytes"] == 42
