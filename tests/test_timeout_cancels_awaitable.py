"""Timeout must cancel the awaited coroutine, not only detach from it."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from dds_core.application.timeout_guard import run_with_timeout


def test_timeout_cancels_awaited_coroutine() -> None:
    cancelled = asyncio.Event()

    async def work() -> None:
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            cancelled.set()
            raise

    async def scenario() -> None:
        with pytest.raises(TimeoutError):
            await run_with_timeout(
                work(),
                operation="test.timeout",
                event_bus=SimpleNamespace(publish=lambda _event: None),
                timeout_seconds=0.01,
            )
        await asyncio.wait_for(cancelled.wait(), timeout=1)

    asyncio.run(scenario())
