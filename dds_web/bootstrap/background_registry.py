"""Registry for owned background tasks with deterministic shutdown."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any


class BackgroundTaskRegistry:
    def __init__(self) -> None:
        self._tasks: dict[str, asyncio.Task[Any]] = {}

    def start(self, name: str, coro: Coroutine[Any, Any, Any]) -> asyncio.Task[Any]:
        if name in self._tasks and not self._tasks[name].done():
            raise RuntimeError(f"background task already running: {name}")
        task = asyncio.create_task(coro, name=name)
        self._tasks[name] = task
        def _remove(_task: asyncio.Task[Any], key: str = name) -> None:
            self._tasks.pop(key, None)

        task.add_done_callback(_remove)
        return task

    async def stop(self, timeout: float = 15.0) -> None:
        tasks = [task for task in self._tasks.values() if not task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.wait(tasks, timeout=timeout)
        for task in tasks:
            if not task.done():
                task.cancel()
        self._tasks.clear()
