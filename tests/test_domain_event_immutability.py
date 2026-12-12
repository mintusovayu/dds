"""Domain events are frozen dataclasses and reject mutation."""

from __future__ import annotations

import dataclasses
import inspect

from dds_core.domain import events as event_module
from dds_core.domain.events import Event


def test_all_event_types_are_frozen_dataclasses() -> None:
    classes = [
        obj
        for _, obj in inspect.getmembers(event_module, inspect.isclass)
        if issubclass(obj, Event) and obj is not Event and obj.__module__ == Event.__module__
    ]
    assert classes
    for cls in classes:
        assert dataclasses.is_dataclass(cls)
        assert cls.__dataclass_params__.frozen, cls.__name__
