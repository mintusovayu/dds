"""Durable startup telemetry (backup/migration) for the monitoring screen."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

DEFAULT_PATH = "dds-startup-events.jsonl"


def startup_telemetry_path() -> str:
    return os.environ.get("DDS_STARTUP_TELEMETRY_FILE", DEFAULT_PATH)


def record_startup_event(event_type: str, **payload: Any) -> None:
    path = startup_telemetry_path()
    try:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        event = {"event_type": event_type, "source": "startup", "timestamp": time.time(), **payload}
        with target.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, ensure_ascii=False) + "\n")
    except OSError:
        return


def read_startup_events(limit: int = 100) -> dict[str, Any]:
    path = startup_telemetry_path()
    if not Path(path).is_file():
        return {"available": False, "events": []}
    try:
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return {"available": False, "events": []}
    events = []
    for line in lines[-max(1, limit) :]:
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict):
            events.append(item)
    return {"available": True, "events": events}
