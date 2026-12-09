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


def test_memory_budget_reserves_and_releases() -> None:
    from dds_core.application.memory_guard import MemoryBudget

    budget = MemoryBudget(limit_mb=1)
    with budget.reserve(512 * 1024), pytest.raises(MemoryLimitError):
        budget.reserve(600 * 1024)
    with budget.reserve(900 * 1024):
        pass


def test_memory_budget_rejects_single_oversize() -> None:
    from dds_core.application.memory_guard import MemoryBudget

    with pytest.raises(MemoryLimitError):
        MemoryBudget(limit_mb=1).reserve(2 * 1024 * 1024)


def test_preview_and_archive_slots_are_reentrant() -> None:
    import asyncio

    from dds_core.application.memory_guard import archive_slot, preview_slot

    async def scenario() -> None:
        async with preview_slot():
            pass
        async with archive_slot():
            pass

    asyncio.run(scenario())
