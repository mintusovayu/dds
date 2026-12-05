"""BackgroundTaskRegistry shutdown semantics."""

from __future__ import annotations

import asyncio

import pytest
from dds_web.bootstrap.background_registry import BackgroundTaskRegistry


async def test_stop_cancels_and_awaits_tasks() -> None:
    registry = BackgroundTaskRegistry()
    stopped = asyncio.Event()

    async def worker() -> None:
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            stopped.set()
            raise

    task = registry.start("worker", worker())
    await asyncio.sleep(0)
    await registry.stop(timeout=1.0)
    assert task.done()
    assert stopped.is_set()
    async def late() -> None:
        await asyncio.sleep(0)

    with pytest.raises(RuntimeError, match="stopping"):
        registry.start("late", late())


async def test_stop_raises_if_task_ignores_cancellation() -> None:
    registry = BackgroundTaskRegistry()
    release = asyncio.Event()

    async def stubborn() -> None:
        while not release.is_set():
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                await asyncio.sleep(0)
                continue

    task = registry.start("stubborn", stubborn())
    await asyncio.sleep(0)
    with pytest.raises(TimeoutError, match="stubborn"):
        await registry.stop(timeout=0.01, force_timeout=0.01)
    release.set()
    task.cancel()
    await asyncio.wait_for(task, timeout=1.0)
