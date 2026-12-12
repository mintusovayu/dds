"""Read supervisor lifecycle telemetry from the local supervisor."""

from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path
from typing import Any


def supervisor_url() -> str:
    return os.environ.get("DDS_SUPERVISOR_TELEMETRY_URL", "").rstrip("/")


def _action_token() -> str:
    token = os.environ.get("DDS_SUPERVISOR_ACTION_TOKEN", "")
    token_file = os.environ.get("DDS_SUPERVISOR_ACTION_TOKEN_FILE", "")
    if token_file:
        try:
            token = Path(token_file).read_text(encoding="utf-8").strip()
        except OSError:
            return ""
    return token


def fetch_supervisor_telemetry(timeout: float = 1.0) -> dict[str, Any]:
    base = supervisor_url()
    if not base:
        return {"available": False, "events": []}
    token = _action_token()
    headers = {"X-DDS-Supervisor-Token": token} if token else {}
    try:
        request = urllib.request.Request(
            f"{base}/api/bootstrap/telemetry",
            headers=headers,
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError, TypeError):
        return {"available": False, "events": []}
    return {
        "available": True,
        "events": payload.get("events", []) if isinstance(payload, dict) else [],
    }
