"""Тесты event bus и HTTP helper-функций."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from dds_core.domain.events import Event, RequestStarted
from dds_core.infrastructure.event_bus import AsyncEventBus
from dds_web.auth import LoginRequiredException
from dds_web.http_observability import events_middleware, login_required_handler


def _run(coro):
    """Запускает coroutine в отдельном loop, не конфликтуя со smoke."""
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def test_event_bus_pub_sub() -> None:
    async def scenario() -> None:
        bus = AsyncEventBus(max_queue_size=10)
        sub = bus.subscribe({"http.request_started"})
        await bus.start()
        try:
            assert bus.has_subscribers_for_prefix("http.")
            bus.publish(RequestStarted(method="GET", path="/"))
            event = await asyncio.wait_for(sub.get(), timeout=1.0)
            assert event.event_type == "http.request_started"
            assert bus.get_queue_stats()["subscriber_count"] == 1
        finally:
            sub.unsubscribe()
            await bus.stop()

    _run(scenario())


def test_http_events_middleware_publishes() -> None:
    async def scenario() -> None:
        published: list[Event] = []
        bus = SimpleNamespace(
            has_subscribers_for_prefix=lambda prefix: prefix == "http.",
            publish=published.append,
        )
        request = SimpleNamespace(
            method="GET",
            url=SimpleNamespace(path="/search"),
            app=SimpleNamespace(state=SimpleNamespace(event_bus=bus)),
        )
        response = SimpleNamespace(status_code=200)

        async def call_next(_request):
            return response

        assert await events_middleware(request, call_next) is response
        assert [event.event_type for event in published] == [
            "http.request_started",
            "http.request_completed",
        ]

    _run(scenario())


def test_login_required_handler_redirects_safely() -> None:
    async def scenario() -> None:
        request = SimpleNamespace()
        result = await login_required_handler(request, LoginRequiredException("/docs?x=1"))
        assert result.status_code == 303
        assert result.headers["location"].startswith("/login?next=")

    _run(scenario())
