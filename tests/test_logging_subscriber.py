"""Тесты LoggingSubscriber: уровни и запись событий."""

from __future__ import annotations

import json
import logging
from types import SimpleNamespace

from dds_core.infrastructure import logging_subscriber as ls


def test_default_level_mapping_contains_known_events() -> None:
    mapping = ls.default_level_mapping()
    assert mapping["scan.progress"] == logging.DEBUG
    assert mapping["scan.completed"] == logging.INFO
    assert mapping["db.error"] == logging.ERROR


def test_event_types_for_level() -> None:
    subscriber = ls.LoggingSubscriber(level=logging.WARNING)
    types = subscriber.event_types_for_level(logging.WARNING)
    assert "scan.completed" not in types
    assert "db.error" in types
    assert "scan.progress" not in types


def test_handle_event_skips_disabled_level(caplog) -> None:
    subscriber = ls.LoggingSubscriber(level=logging.WARNING)
    event = SimpleNamespace(
        event_type="scan.progress",
        to_dict=lambda: {"event_type": "scan.progress"},
    )
    with caplog.at_level(logging.WARNING, logger="dds.events"):
        subscriber.handle_event(event)
    assert caplog.records == []


def test_handle_event_writes_json(caplog) -> None:
    subscriber = ls.LoggingSubscriber(
        level=logging.DEBUG,
        level_mapping={"custom": logging.WARNING},
    )
    event = SimpleNamespace(
        event_type="custom",
        to_dict=lambda: {"event_type": "custom", "value": "x"},
    )
    with caplog.at_level(logging.DEBUG, logger="dds.events"):
        subscriber.handle_event(event)
    assert len(caplog.records) == 1
    assert json.loads(caplog.records[0].message)["value"] == "x"
    assert caplog.records[0].levelno == logging.WARNING


def test_subscriber_uses_unfiltered_bus_subscription() -> None:
    import asyncio

    from dds_core.infrastructure.event_bus import AsyncEventBus

    async def scenario() -> None:
        bus = AsyncEventBus()
        await bus.start()
        subscriber = ls.LoggingSubscriber(level=logging.INFO)
        try:
            await subscriber.start(bus)
            assert subscriber._subscription is not None
            assert subscriber._subscription.event_types is None
        finally:
            await subscriber.stop()
            await bus.stop()

    asyncio.run(scenario())
