"""Terminal scan events are published at most once per scan id."""

from __future__ import annotations

from types import SimpleNamespace

from dds_core.application.scan.scan_orchestrator import ScanOrchestrator
from dds_core.domain.models import ScanPhase, ScanProgress, ScanStatus


def _orchestrator():
    events: list[object] = []
    obj = object.__new__(ScanOrchestrator)
    obj._terminal_published = set()
    obj._event_bus = SimpleNamespace(publish=events.append)
    obj._scan_executor = None
    obj._indexer = None
    obj._identifier_indexer = None
    obj._suggestion_terms_rebuild = None
    obj._tag_index_rebuild = None
    return obj, events


def test_completed_is_idempotent() -> None:
    obj, events = _orchestrator()
    progress = ScanProgress(phase=ScanPhase.PRIMARY, status=ScanStatus.COMPLETED)
    obj._publish_scan_completed("corr", 11, progress)
    obj._publish_scan_completed("corr", 11, progress)
    assert [event.event_type for event in events] == ["scan.completed"]


def test_cancelled_is_idempotent() -> None:
    obj, events = _orchestrator()
    obj._publish_scan_cancelled("corr", 12)
    obj._publish_scan_cancelled("corr", 12)
    assert [event.event_type for event in events] == ["scan.cancelled"]
