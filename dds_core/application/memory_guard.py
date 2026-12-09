"""Best-effort process memory guard for preview/render operations."""

from __future__ import annotations

import os


class MemoryLimitError(RuntimeError):
    """The process crossed the configured memory limit."""


def rss_mb() -> float | None:
    """Return process RSS in MiB, or ``None`` when unavailable."""
    try:
        import resource

        value = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        # Linux reports KiB, macOS bytes.
        return round(value / (1024.0 * 1024.0) if os.uname().sysname == "Darwin" else value / 1024.0, 1)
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
