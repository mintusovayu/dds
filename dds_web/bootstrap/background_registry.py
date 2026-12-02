"""Registry for owned background tasks with deterministic shutdown."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Coroutine
from typing import Any

_LOGGER = logging.getLogger(__name__)


class BackgroundTaskRegistry:
    """Owns named background tasks and stops them deterministically."""

    def __init__(self) -> None:
        self._tasks: dict[str, asyncio.Task[Any]] = {}
        self._stopping = False

    def start(self, name: str, coro: Coroutine[Any, Any, Any]) -> asyncio.Task[Any]:
        if self._stopping:
            coro.close()
            raise RuntimeError("background task registry is stopping")
        if name in self._tasks and not self._tasks[name].done():
            coro.close()
            raise RuntimeError(f"background task already running: {name}")
        task = asyncio.create_task(coro, name=name)
        self._tasks[name] = task

        def _remove(_task: asyncio.Task[Any], key: str = name) -> None:
            self._tasks.pop(key, None)

        task.add_done_callback(_remove)
        return task

    async def stop(self, timeout: float = 15.0, force_timeout: float = 2.0) -> None:
        """Cancel and await all tasks; fail closed if they do not stop.

        Tasks are not removed from the registry until they actually finish.
        A second timeout raises so that the caller does not close the DB
        while a task may still be using it.
        """
        self._stopping = True
        tasks = [task for task in self._tasks.values() if not task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            _done, pending = await asyncio.wait(tasks, timeout=timeout)
            if pending:
                for task in pending:
                    task.cancel()
                _done2, pending2 = await asyncio.wait(pending, timeout=force_timeout)
                if pending2:
                    names = ", ".join(task.get_name() for task in pending2)
                    _LOGGER.error("background tasks did not stop: %s", names)
                    raise TimeoutError(f"background tasks did not stop: {names}")
        # Remove only tasks that are done; callbacks normally do it.
        for name, task in list(self._tasks.items()):
            if task.done():
                self._tasks.pop(name, None)
