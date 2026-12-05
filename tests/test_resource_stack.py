"""Startup ResourceStack closes resources in reverse order."""

from __future__ import annotations

import asyncio

from dds_web.bootstrap.resource_stack import ResourceStack


def test_resources_close_in_reverse_order_and_errors_are_isolated() -> None:
    calls: list[str] = []

    def sync_close() -> None:
        calls.append("sync")

    async def async_close() -> None:
        calls.append("async")

    def broken() -> None:
        calls.append("broken")
        raise RuntimeError("boom")

    async def scenario() -> None:
        stack = ResourceStack()
        stack.add("sync", sync_close)
        stack.add("async", async_close)
        stack.add("broken", broken)
        await stack.aclose(timeout=1.0)
        assert calls == ["broken", "async", "sync"]

    asyncio.run(scenario())
