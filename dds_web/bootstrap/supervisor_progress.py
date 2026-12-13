"""Safe public progress/status projections for the supervisor."""

from __future__ import annotations

import time
from typing import Any

from dds_core.domain import config as core_config
from dds_web.bootstrap.startup_status import read_startup_status


def age_seconds(updated_at: Any) -> float | None:
    try:
        return max(0.0, round(time.time() - float(updated_at), 1))
    except (TypeError, ValueError):
        return None


def eta_seconds(progress: float | None, started_at: float | None) -> float | None:
    if progress is None or started_at is None or progress <= 0:
        return None
    elapsed = max(0.0, time.monotonic() - started_at)
    return round(elapsed * (100.0 - min(100.0, progress)) / progress, 1)


def public_text(value: Any, limit: int = 240) -> str:
    text = " ".join(str(value or "").split())
    return text[:limit]


def update_action_progress(state: Any, stage: str, done: int = 0, total: int = 0) -> None:
    with state.lock:
        state.action_stage = stage
        state.action_done = max(0, int(done))
        state.action_total = max(0, int(total))
        state.action_progress = (
            min(100.0, 100.0 * state.action_done / state.action_total)
            if state.action_total
            else None
        )


def public_snapshot(state: Any) -> dict[str, Any]:
    with state.lock:
        status = read_startup_status(state.status_path) or {}
        child_alive = bool(state.child is not None and state.child.poll() is None)
        progress = status.get("progress")
        if progress is not None:
            progress = max(0.0, min(100.0, float(progress)))
        return {
            "ready": state.ready,
            "version": core_config.APP_VERSION,
            "phase": status.get("phase", "starting"),
            "message": public_text(status.get("message", "")),
            "stage": public_text(status.get("stage", "")),
            "progress": progress,
            "bytes_done": int(status.get("bytes_done", 0) or 0),
            "bytes_total": int(status.get("bytes_total", 0) or 0),
            "updated_at": status.get("updated_at"),
            "age_seconds": age_seconds(status.get("updated_at")),
            "worker_alive": child_alive,
            "supervisor_pid": state.supervisor_pid,
            "elapsed_seconds": round(time.monotonic() - state.started_at, 1),
            "action": state.action,
            "action_stage": state.action_stage,
            "action_progress": state.action_progress,
            "action_done": state.action_done,
            "action_total": state.action_total,
            "action_elapsed_seconds": (
                round(time.monotonic() - state.action_started_at, 1)
                if state.action_started_at is not None
                else None
            ),
            "action_eta_seconds": eta_seconds(state.action_progress, state.action_started_at),
            "action_status": (
                "running" if state.action else ("done" if state.action_result else "idle")
            ),
            "restart_count": state.restart_count,
            "next_restart_in_seconds": (
                max(0.0, round(state.next_restart_at - time.monotonic(), 1))
                if state.next_restart_at is not None
                else None
            ),
            "last_crash_error": bool(state.last_crash_error),
        }
