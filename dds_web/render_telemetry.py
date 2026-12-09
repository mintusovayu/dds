"""Read render-worker telemetry written by a separate process."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def render_telemetry_path() -> str:
    return os.environ.get("DDS_RENDER_TELEMETRY_FILE", "")


def read_render_events(limit: int = 100) -> dict[str, Any]:
    path = render_telemetry_path()
    if not path or not Path(path).is_file():
        return {"available": False, "events": []}
    try:
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return {"available": False, "events": []}
    events: list[dict[str, Any]] = []
    for line in lines[-max(1, limit) :]:
        try:
            payload = json.loads(line)
        except ValueError:
            continue
        if isinstance(payload, dict):
            events.append(payload)
    return {"available": True, "events": events}
