"""Background task registry owns and drains tasks."""

from __future__ import annotations

import asyncio

from dds_web.bootstrap.background_registry import BackgroundTaskRegistry


def test_registry_cancels_and_drains_tasks() -> None:
    async def scenario() -> None:
        registry = BackgroundTaskRegistry()
        stopped = asyncio.Event()

        async def worker() -> None:
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                stopped.set()
                raise

        registry.start("worker", worker())
        await asyncio.sleep(0.01)
        await registry.stop(timeout=1.0)
        assert stopped.is_set()

    asyncio.run(scenario())


def test_registry_rejects_duplicate_name() -> None:
    async def scenario() -> None:
        registry = BackgroundTaskRegistry()
        task = registry.start("same", asyncio.sleep(1))
        try:
            duplicate = asyncio.sleep(1)
            try:
                registry.start("same", duplicate)
            except RuntimeError:
                duplicate.close()
            else:
                raise AssertionError("duplicate task name accepted")
        finally:
            task.cancel()
            await registry.stop(timeout=1.0)

    asyncio.run(scenario())
