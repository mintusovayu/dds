"""Process/hardware metrics without mandatory psutil."""

from __future__ import annotations

import importlib
import os
import time
from pathlib import Path
from typing import Any

from dds_core.application.memory_guard import rss_mb

resource: Any
try:
    resource = importlib.import_module("resource")
except ImportError:  # Windows
    resource = None


def _proc_status() -> dict[str, int]:
    values: dict[str, int] = {}
    try:
        for line in Path("/proc/self/status").read_text(encoding="utf-8").splitlines():
            if ":" not in line:
                continue
            key, value = line.split(":", 1)
            if key in {"VmRSS", "VmHWM", "Threads"}:
                values[key] = int(value.strip().split()[0])
    except (OSError, ValueError):
        pass
    return values


def _proc_io() -> dict[str, int]:
    values: dict[str, int] = {}
    try:
        for line in Path("/proc/self/io").read_text(encoding="utf-8").splitlines():
            if ":" in line:
                key, value = line.split(":", 1)
                if key in {"read_bytes", "write_bytes"}:
                    values[key] = int(value.strip())
    except (OSError, ValueError):
        pass
    return values


def _open_files() -> int | None:
    try:
        return len(list(Path("/proc/self/fd").iterdir()))
    except OSError:
        return None


def collect_process_metrics() -> dict[str, Any]:
    """Best-effort process/hardware snapshot."""
    usage = resource.getrusage(resource.RUSAGE_SELF) if resource is not None else None
    status = _proc_status()
    io = _proc_io()
    result: dict[str, Any] = {
        "pid": os.getpid(),
        "rss_mb": rss_mb(),
        "rss_peak_mb": round(status["VmHWM"] / 1024, 1) if "VmHWM" in status else None,
        "threads": status.get("Threads"),
        "open_files": _open_files(),
        "cpu_user_seconds": round(usage.ru_utime, 3) if usage is not None else None,
        "cpu_system_seconds": round(usage.ru_stime, 3) if usage is not None else None,
        "read_bytes": io.get("read_bytes"),
        "write_bytes": io.get("write_bytes"),
        "load_1m": None,
        "collected_at": time.time(),
    }
    try:
        result["load_1m"] = round(os.getloadavg()[0], 3)
    except (AttributeError, OSError):
        pass
    return result
