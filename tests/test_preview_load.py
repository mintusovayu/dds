"""Backpressure/load regressions for preview concurrency and memory budget."""

from __future__ import annotations

import asyncio

from dds_core.application.memory_guard import (
    MemoryBudget,
    MemoryLimitError,
    archive_slot,
    preview_slot,
)


def test_preview_slots_limit_parallel_work() -> None:
    active = 0
    peak = 0
    lock = asyncio.Lock()

    async def work() -> None:
        nonlocal active, peak
        async with preview_slot():
            async with lock:
                active += 1
                peak = max(peak, active)
            await asyncio.sleep(0.01)
            async with lock:
                active -= 1

    async def scenario() -> None:
        await asyncio.gather(*(work() for _ in range(16)))

    asyncio.run(scenario())
    assert peak <= 4


def test_archive_slots_limit_parallel_work() -> None:
    active = 0
    peak = 0

    async def work() -> None:
        nonlocal active, peak
        async with archive_slot():
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0.01)
            active -= 1

    async def scenario() -> None:
        await asyncio.gather(*(work() for _ in range(16)))

    asyncio.run(scenario())
    assert peak <= 4


def test_memory_budget_rejects_concurrent_overcommit() -> None:
    budget = MemoryBudget(limit_mb=4)
    from contextlib import ExitStack

    acquired = 0
    with ExitStack() as stack:
        for _ in range(16):
            try:
                stack.enter_context(budget.reserve(1024 * 1024))
                acquired += 1
            except MemoryLimitError:
                pass
    assert acquired == 4
