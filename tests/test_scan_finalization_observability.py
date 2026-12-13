"""Finalization must be visible as a first-class stage."""

from __future__ import annotations

import pytest
from dds_core.application.scan.scan_finalization import ScanFinalizationService
from dds_core.domain.events import (
    ScanFinalizationCompleted,
    ScanFinalizationProgress,
    ScanFinalizationStarted,
)
from dds_core.domain.models import ScanPhase, ScanProgress, ScanStatus


class _Bus:
    def __init__(self) -> None:
        self.events = []

    def publish(self, event) -> None:
        self.events.append(event)


class _Identifier:
    def rebuild_changed_since(self, _since: str, progress=None) -> int:
        if progress is not None:
            progress(1, 2)
            progress(2, 2)
        return 2


@pytest.mark.asyncio
async def test_finalization_emits_start_progress_completed() -> None:
    bus = _Bus()
    service = ScanFinalizationService(
        event_bus=bus,  # type: ignore[arg-type]
        scan_executor=None,
        identifier_indexer=_Identifier(),  # type: ignore[arg-type]
    )
    progress = ScanProgress(
        phase=ScanPhase.PRIMARY,
        status=ScanStatus.COMPLETED,
        total_files=2,
        processed_files=2,
        indexed_files=2,
    )
    service.publish_finalization_started("corr", 7)
    await service.rebuild_identifier_index(
        progress,
        scan_started_at="2026-12-12T00:00:00+00:00",
        correlation_id="corr",
        scan_id=7,
    )
    service.publish_finalization_completed("corr", 7, 1.5, "completed")
    assert any(isinstance(event, ScanFinalizationStarted) for event in bus.events)
    stages = [event.stage for event in bus.events if isinstance(event, ScanFinalizationProgress)]
    assert "identifier_index" in stages
    assert any(isinstance(event, ScanFinalizationCompleted) for event in bus.events)
