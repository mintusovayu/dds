"""Восстановление событий DDS из JSON-совместимого словаря."""

from __future__ import annotations

import dataclasses
from typing import Any

from . import events as event_module
from .events import Event

_BY_TYPE: dict[str, type[Event]] = {}
for _obj in vars(event_module).values():
    if (
        isinstance(_obj, type)
        and issubclass(_obj, Event)
        and _obj is not Event
        and isinstance(getattr(_obj, "event_type", None), str)
    ):
        _BY_TYPE[_obj.event_type] = _obj


def event_from_dict(data: dict[str, Any]) -> Event:
    """Создаёт событие по ``event_type``; неизвестные — generic Event."""
    event_type = str(data.get("event_type") or "event")
    cls = _BY_TYPE.get(event_type)
    if cls is None:
        return Event(
            correlation_id=str(data.get("correlation_id") or ""),
            timestamp=float(data.get("timestamp") or 0.0),
            source=str(data.get("source") or ""),
            stage=str(data.get("stage") or ""),
        )
    allowed = {f.name for f in dataclasses.fields(cls) if f.init}
    kwargs = {k: v for k, v in data.items() if k in allowed}
    return cls(**kwargs)
