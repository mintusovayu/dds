"""Cross-process state guard for backup/restore maintenance commands."""

from __future__ import annotations

import ctypes
import json
import os
import sys
import time
import uuid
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
    token: str = ""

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
    token = ""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(payload, dict):
            command = str(payload.get("command") or command)
            pid = int(payload.get("pid") or 0)
            started_at = float(payload.get("started_at") or started_at)
            token = str(payload.get("token") or "")
    except (OSError, ValueError, TypeError):
        pass
    if age > STALE_SECONDS:
        # A long backup/restore can legitimately exceed the stale
        # threshold.  Never reclaim a lock while its owner is alive:
        # doing so allowed a second maintenance command to overlap.
        if _pid_alive(pid):
            return MaintenanceLockInfo(path, command, pid, started_at, age, token)
        try:
            path.unlink()
        except OSError:
            pass
        return None
    return MaintenanceLockInfo(path, command, pid, started_at, age, token)


def _pid_alive(pid: int) -> bool:
    """Best-effort liveness check for a lock owner (POSIX/Windows)."""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        return _windows_pid_alive(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _windows_pid_alive(pid: int) -> bool:
    """Check a Windows PID without ``os.kill`` (which terminates)."""
    from ctypes import windll  # type: ignore[attr-defined]

    kernel32 = windll.kernel32
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    kernel32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    process_query_limited_information = 0x1000
    handle = kernel32.OpenProcess(process_query_limited_information, False, pid)
    if not handle:
        # No handle means no verifiable live owner; do not steal.
        return False
    try:
        code = ctypes.c_ulong()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return int(code.value) == 259  # STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


_OWNED_LOCKS: dict[Path, str] = {}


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
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            # The lock may have been reclaimed between inspect_lock()
            # and the retry.  Never leak a raw FileExistsError.
            state = inspect_lock(directory_path)
            if state is not None:
                raise MaintenanceBusyError(state.command, state.as_dict().__str__()) from None
            raise MaintenanceBusyError("unknown", "maintenance lock race") from None
    token = uuid.uuid4().hex
    next_state = transition(MaintenanceState.IDLE, MaintenanceCommand(command))
    payload = {
        "command": next_state.value,
        "pid": os.getpid(),
        "started_at": time.time(),
        "token": token,
    }
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False)
        stream.flush()
        os.fsync(stream.fileno())
    _OWNED_LOCKS[path.resolve()] = token
    return path


def release(path: Path) -> None:
    """Release only a lock acquired by this process/owner token."""
    resolved = path.resolve()
    token = _OWNED_LOCKS.pop(resolved, None)
    if token is None:
        return
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return
    if not isinstance(payload, dict):
        return
    if payload.get("token") != token or int(payload.get("pid") or 0) != os.getpid():
        return
    path.unlink(missing_ok=True)
