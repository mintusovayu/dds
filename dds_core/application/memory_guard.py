"""Best-effort process memory guard for preview/render operations."""

from __future__ import annotations

import asyncio
import os
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager


class MemoryLimitError(RuntimeError):
    """The process crossed the configured memory limit."""


def _windows_rss_mb() -> float | None:
    """Return working-set size via PSAPI on Windows."""
    try:
        import ctypes
        from ctypes import wintypes

        class _Counters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = _Counters()
        counters.cb = ctypes.sizeof(counters)
        windll = getattr(ctypes, "WinDLL", None)
        if windll is None:
            return None
        kernel32 = windll("kernel32", use_last_error=True)
        psapi = windll("psapi", use_last_error=True)
        if not psapi.GetProcessMemoryInfo(
            kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb
        ):
            return None
        return round(float(counters.WorkingSetSize) / (1024.0 * 1024.0), 1)
    except Exception:
        return None


def rss_mb() -> float | None:
    """Return process RSS in MiB, or ``None`` when unavailable."""
    if os.name == "nt":
        return _windows_rss_mb()
    try:
        import resource

        value = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        # Linux reports KiB, macOS bytes.
        return round(
            value / (1024.0 * 1024.0) if os.uname().sysname == "Darwin" else value / 1024.0,
            1,
        )
    except Exception:
        return None


def check_memory_limit(limit_mb: int | None = None) -> None:
    """Fail closed when RSS exceeds ``DDS_MEMORY_LIMIT_MB``.

    A zero/negative limit disables the guard.  On platforms without
    ``resource`` the check is a no-op.
    """
    if limit_mb is None:
        try:
            limit_mb = int(os.environ.get("DDS_MEMORY_LIMIT_MB", "0"))
        except ValueError:
            return
    if limit_mb <= 0:
        return
    current = rss_mb()
    if current is not None and current > limit_mb:
        raise MemoryLimitError(
            f"Память процесса {current:.0f} МБ превышает лимит {limit_mb} МБ."
        )


class MemoryBudget:
    """Process-wide reservation budget for preview/render operations."""

    def __init__(self, limit_mb: int | None = None) -> None:
        self._limit_mb = limit_mb
        self._reserved = 0
        self._lock = threading.Lock()

    @property
    def limit_mb(self) -> int:
        if self._limit_mb is not None:
            return self._limit_mb
        try:
            return int(os.environ.get("DDS_MEMORY_LIMIT_MB", "0"))
        except ValueError:
            return 0

    def reserve(self, estimated_bytes: int) -> _Reservation:
        limit = self.limit_mb
        if limit <= 0:
            return _Reservation(self, 0)
        estimate = max(0, int(estimated_bytes))
        with self._lock:
            if estimate > limit * 1024 * 1024:
                raise MemoryLimitError(
                    f"Операция требует {estimate / (1024 ** 2):.0f} МБ, "
                    f"лимит {limit} МБ."
                )
            if self._reserved + estimate > limit * 1024 * 1024:
                raise MemoryLimitError("Недостаточно свободного memory budget.")
            self._reserved += estimate
        return _Reservation(self, estimate)

    def release(self, amount: int) -> None:
        with self._lock:
            self._reserved = max(0, self._reserved - amount)


class _Reservation:
    def __init__(self, budget: MemoryBudget, amount: int) -> None:
        self._budget = budget
        self._amount = amount

    def __enter__(self) -> _Reservation:
        return self

    def __exit__(self, *_args: object) -> None:
        self._budget.release(self._amount)


_BUDGET = MemoryBudget()


def reserve_memory(estimated_bytes: int) -> _Reservation:
    """Reserve estimated memory for one preview/render operation."""
    return _BUDGET.reserve(estimated_bytes)



def _concurrency(name: str, default: int = 4) -> int:
    try:
        return max(1, int(os.environ.get(name, str(default))))
    except ValueError:
        return default


_PREVIEW_SLOTS = asyncio.Semaphore(_concurrency("DDS_PREVIEW_CONCURRENCY"))
_ARCHIVE_SLOTS = asyncio.Semaphore(_concurrency("DDS_ARCHIVE_CONCURRENCY"))


@asynccontextmanager
async def preview_slot(timeout: float = 5.0) -> AsyncIterator[None]:
    """Bound concurrent Office previews in this process."""
    try:
        await asyncio.wait_for(_PREVIEW_SLOTS.acquire(), timeout=timeout)
    except TimeoutError as exc:
        raise MemoryLimitError("Очередь preview перегружена.") from exc
    try:
        yield
    finally:
        _PREVIEW_SLOTS.release()


@asynccontextmanager
async def archive_slot(timeout: float = 5.0) -> AsyncIterator[None]:
    """Bound concurrent archive extractions in this process."""
    try:
        await asyncio.wait_for(_ARCHIVE_SLOTS.acquire(), timeout=timeout)
    except TimeoutError as exc:
        raise MemoryLimitError("Очередь распаковки перегружена.") from exc
    try:
        yield
    finally:
        _ARCHIVE_SLOTS.release()
