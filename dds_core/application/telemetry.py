"""Bounded telemetry envelopes and ring buffer."""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from dds_core.domain.events import Event

SEVERITY_BY_PREFIX = (
    ("scan.", "info"),
    ("db.error", "error"),
    ("db.degraded", "warning"),
    ("operation.timed_out", "warning"),
    ("file.processing_failed", "warning"),
    ("background_task.failed", "error"),
    ("module.load_failed", "error"),
    ("dwg.", "error"),
    ("coord.anomaly_detected", "warning"),
    ("http.", "debug"),
)


def severity_for(event_type: str) -> str:
    for prefix, severity in SEVERITY_BY_PREFIX:
        if event_type.startswith(prefix):
            return severity
    return "info"


@dataclass(frozen=True)
class TelemetryEvent:
    schema_version: int
    event_id: int
    event_type: str
    ts: float
    source: str
    stage: str
    severity: str
    correlation_id: str
    payload: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_event(cls, event: Event, event_id: int) -> TelemetryEvent:
        data = event.to_dict()
        payload = {
            key: value
            for key, value in data.items()
            if key
            not in {
                "event_type",
                "timestamp",
                "source",
                "stage",
                "correlation_id",
                "event_id",
            }
        }
        severity = severity_for(event.event_type)
        if event.event_type.startswith("http."):
            status = payload.get("status_code", payload.get("status"))
            try:
                code = int(status or 0)
            except (TypeError, ValueError):
                code = 0
            if code >= 500:
                severity = "error"
            elif code >= 400:
                severity = "warning"
        return cls(
            schema_version=1,
            event_id=event_id,
            event_type=event.event_type,
            ts=float(event.timestamp or time.time()),
            source=event.source,
            stage=event.stage,
            severity=severity,
            correlation_id=event.correlation_id,
            payload=payload,
        )


class TelemetryRing:
    """Thread-safe bounded ring with explicit drop accounting."""

    def __init__(self, max_events: int = 2000) -> None:
        self._events: deque[TelemetryEvent] = deque(maxlen=max(1, max_events))
        self._lock = threading.Lock()
        self._next_id = 1
        self.dropped = 0
        self._max_events = max(1, max_events)

    def append(self, event: Event) -> TelemetryEvent | None:
        with self._lock:
            if len(self._events) == self._max_events:
                self.dropped += 1
            item = TelemetryEvent.from_event(event, self._next_id)
            self._next_id += 1
            self._events.append(item)
            return item

    def events_after(self, last_id: int, limit: int = 500) -> tuple[list[dict[str, Any]], bool]:
        last_id = max(0, int(last_id))
        with self._lock:
            items = [item for item in self._events if item.event_id > last_id]
            if items:
                items = items[-max(1, int(limit)) :]
            gap = bool(items) and items[0].event_id > last_id + 1
        return [item.__dict__.copy() for item in items], gap

    def snapshot(self, limit: int = 200) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._events)[-max(0, int(limit)) :]
        return [item.__dict__.copy() for item in items]

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "size": len(self._events),
                "max_events": self._max_events,
                "dropped": self.dropped,
            }


class TelemetryCollector:
    """Consume all bus events into a bounded ring."""

    def __init__(self, bus: Any, ring: TelemetryRing) -> None:
        self._bus = bus
        self.ring = ring
        self._subscription: Any = None
        self._task: Any = None

    async def run(self) -> None:
        self._subscription = self._bus.subscribe(None, max_queue_size=1000)
        try:
            while True:
                event = await self._subscription.get()
                self.ring.append(event)
        except Exception:
            return
