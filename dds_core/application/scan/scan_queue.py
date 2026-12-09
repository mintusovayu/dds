"""Операции с asyncio-очередями, учитывающие кооперативную отмену."""

from __future__ import annotations

import asyncio
from typing import TypeVar

_T = TypeVar("_T")


async def wait_task_or_cancel(
    queue: asyncio.Queue[_T],
    cancel_event: asyncio.Event | None,
) -> _T | None:
    """Ждёт элемент очереди или отмену с приоритетом отмены."""
    if cancel_event is None:
        raise RuntimeError("_cancel_event не инициализирован")
    get_task: asyncio.Task[_T] = asyncio.create_task(queue.get())
    cancel_task: asyncio.Task[bool] = asyncio.create_task(cancel_event.wait())
    done, _ = await asyncio.wait(
        {get_task, cancel_task},
        return_when=asyncio.FIRST_COMPLETED,
    )
    if cancel_task in done:
        get_task.cancel()
        try:
            await get_task
        except asyncio.CancelledError:
            pass
        return None
    cancel_task.cancel()
    try:
        await cancel_task
    except asyncio.CancelledError:
        pass
    return get_task.result()


async def put_or_cancel(
    queue: asyncio.Queue[_T],
    item: _T,
    cancel_event: asyncio.Event | None,
) -> bool:
    """Кладёт элемент, прерываясь при отмене."""
    if cancel_event is None:
        await queue.put(item)
        return True
    put_task = asyncio.create_task(queue.put(item))
    cancel_task = asyncio.create_task(cancel_event.wait())
    done, _ = await asyncio.wait(
        {put_task, cancel_task},
        return_when=asyncio.FIRST_COMPLETED,
    )
    if cancel_task in done:
        put_task.cancel()
        try:
            await put_task
        except asyncio.CancelledError:
            pass
        return False
    cancel_task.cancel()
    try:
        await cancel_task
    except asyncio.CancelledError:
        pass
    return True


class QueueSentinel:
    """Уникальный маркер завершения очереди."""

    __slots__ = ()


QUEUE_SENTINEL = QueueSentinel()
