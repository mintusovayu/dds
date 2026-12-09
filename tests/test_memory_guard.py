"""Memory guard for preview/render workloads."""

from __future__ import annotations

import pytest
from dds_core.application.memory_guard import MemoryLimitError, check_memory_limit


def test_memory_limit_disabled_by_default(monkeypatch) -> None:
    monkeypatch.delenv("DDS_MEMORY_LIMIT_MB", raising=False)
    check_memory_limit()


def test_memory_limit_rejects_over_budget(monkeypatch) -> None:
    monkeypatch.setattr("dds_core.application.memory_guard.rss_mb", lambda: 100.0)
    with pytest.raises(MemoryLimitError):
        check_memory_limit(limit_mb=50)


def test_memory_limit_accepts_under_budget(monkeypatch) -> None:
    monkeypatch.setattr("dds_core.application.memory_guard.rss_mb", lambda: 10.0)
    check_memory_limit(limit_mb=50)


def test_windows_rss_path(monkeypatch) -> None:
    import dds_core.application.memory_guard as guard

    monkeypatch.setattr(guard.os, "name", "nt")
    monkeypatch.setattr(guard, "_windows_rss_mb", lambda: 42.0)
    assert guard.rss_mb() == 42.0
