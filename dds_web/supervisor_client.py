"""Read supervisor lifecycle telemetry from the local supervisor."""

from __future__ import annotations

import json
import os
import urllib.request
from typing import Any


def supervisor_url() -> str:
    return os.environ.get("DDS_SUPERVISOR_TELEMETRY_URL", "").rstrip("/")


def fetch_supervisor_telemetry(timeout: float = 1.0) -> dict[str, Any]:
    base = supervisor_url()
    if not base:
        return {"available": False, "events": []}
    try:
        with urllib.request.urlopen(
            f"{base}/api/bootstrap/telemetry", timeout=timeout
        ) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError, TypeError):
        return {"available": False, "events": []}
    return {
        "available": True,
        "events": payload.get("events", []) if isinstance(payload, dict) else [],
    }
