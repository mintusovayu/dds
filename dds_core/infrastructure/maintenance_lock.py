"""Cross-process state guard for backup/restore maintenance commands."""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

from ..domain.maintenance import (
    MaintenanceBusyError,
    MaintenanceCommand,
    MaintenanceState,
    transition,
)

LOCK_NAME = ".dds_maintenance.lock"
STALE_SECONDS = 6 * 3600


@dataclass(frozen=True)
class MaintenanceLockInfo:
    path: Path
    command: str
    pid: int
    started_at: float
    age_seconds: float

    def as_dict(self) -> dict[str, object]:
        return {
            "command": self.command,
            "pid": self.pid,
            "started_at": self.started_at,
            "age_seconds": round(self.age_seconds, 1),
        }


def inspect_lock(directory: str | Path) -> MaintenanceLockInfo | None:
    """Return the current lock state, or ``None`` when idle/stale."""
    path = Path(directory) / LOCK_NAME
    try:
        stat = path.stat()
    except OSError:
        return None
    age = max(0.0, time.time() - stat.st_mtime)
    command = "unknown"
    pid = 0
    started_at = stat.st_mtime
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(payload, dict):
            command = str(payload.get("command") or command)
            pid = int(payload.get("pid") or 0)
            started_at = float(payload.get("started_at") or started_at)
    except (OSError, ValueError, TypeError):
        pass
    if age > STALE_SECONDS:
        try:
            path.unlink()
        except OSError:
            pass
        return None
    return MaintenanceLockInfo(path, command, pid, started_at, age)


def acquire(directory: str | Path, command: str) -> Path:
    """Acquire the directory-wide maintenance lock for one command."""
    directory_path = Path(directory)
    directory_path.mkdir(parents=True, exist_ok=True)
    path = directory_path / LOCK_NAME
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        state = inspect_lock(directory_path)
        if state is not None:
            raise MaintenanceBusyError(state.command, state.as_dict().__str__()) from None
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    next_state = transition(MaintenanceState.IDLE, MaintenanceCommand(command))
    payload = {
        "command": next_state.value,
        "pid": os.getpid(),
        "started_at": time.time(),
    }
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False)
        stream.flush()
        os.fsync(stream.fileno())
    return path


def release(path: Path) -> None:
    path.unlink(missing_ok=True)
