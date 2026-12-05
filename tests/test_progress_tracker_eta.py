"""Тесты метрик времени в ``ScanProgressTracker``.

Проверяют расчёт ``elapsed_seconds``, ``rate_files_per_second`` и
``eta_seconds`` на управляемых часах (``time.monotonic``
подменяется), а также передачу метрик в событие
``ScanProgressUpdated``.

Сценарии:

1. после обработки половины файлов ETA = оставшееся / скорость;
2. при завершении (``processed == total``) ETA = ``None``;
3. смена этапа отражается в ``stage``;
4. ``publish_throttled(force=True)`` передаёт метрики в событие.
"""

from __future__ import annotations

import pytest
from dds_core.application import progress_tracker as tracker_module
from dds_core.application.progress_tracker import ScanProgressTracker
from dds_core.domain.events import ScanProgressUpdated


class _CaptureEventBus:
    """Заглушка ``IEventBus``, сохраняющая опубликованные события."""

    def __init__(self) -> None:
        self.events: list[ScanProgressUpdated] = []

    def publish(self, event: ScanProgressUpdated) -> None:
        self.events.append(event)


def test_eta_and_rate_are_computed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """50 из 100 файлов за 10 с → rate=5, eta=10."""
    clock = {"now": 1000.0}
    monkeypatch.setattr(
        tracker_module.time,
        "monotonic",
        lambda: clock["now"],
    )
    tracker = ScanProgressTracker(_CaptureEventBus())  # type: ignore[arg-type]
    tracker.configure("corr")
    tracker.set_total_files(100)
    tracker.record_extract_result(50, 0)

    clock["now"] = 1010.0
    progress = tracker.get_progress()

    assert progress.elapsed_seconds == pytest.approx(10.0)
    assert progress.rate_files_per_second == pytest.approx(5.0)
    assert progress.eta_seconds == pytest.approx(10.0)
    assert progress.stage == "directory_scan"


def test_eta_is_none_when_finished(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """При processed == total ETA не рассчитывается."""
    clock = {"now": 2000.0}
    monkeypatch.setattr(
        tracker_module.time,
        "monotonic",
        lambda: clock["now"],
    )
    tracker = ScanProgressTracker(_CaptureEventBus())  # type: ignore[arg-type]
    tracker.configure("corr")
    tracker.set_total_files(10)
    tracker.record_extract_result(10, 0)

    clock["now"] = 2020.0
    progress = tracker.get_progress()

    assert progress.elapsed_seconds == pytest.approx(20.0)
    assert progress.eta_seconds is None


def test_stage_is_stored(monkeypatch: pytest.MonkeyPatch) -> None:
    """``set_stage`` отражается в снапшоте прогресса."""
    clock = {"now": 3000.0}
    monkeypatch.setattr(
        tracker_module.time,
        "monotonic",
        lambda: clock["now"],
    )
    tracker = ScanProgressTracker(_CaptureEventBus())  # type: ignore[arg-type]
    tracker.configure("corr")
    tracker.set_stage("extracting")

    assert tracker.get_progress().stage == "extracting"


def test_published_event_contains_metrics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Событие прогресса содержит метрики времени."""
    clock = {"now": 4000.0}
    monkeypatch.setattr(
        tracker_module.time,
        "monotonic",
        lambda: clock["now"],
    )
    bus = _CaptureEventBus()
    tracker = ScanProgressTracker(bus)  # type: ignore[arg-type]
    tracker.configure("corr")
    tracker.set_total_files(10)
    tracker.record_extract_result(5, 0)

    clock["now"] = 4005.0
    tracker.publish_throttled(scan_id=1, stage="hashing", force=True)

    assert len(bus.events) == 1
    event = bus.events[0]
    assert event.stage == "hashing"
    assert event.elapsed_seconds == pytest.approx(5.0)
    assert event.rate_files_per_second == pytest.approx(1.0)
    assert event.eta_seconds == pytest.approx(5.0)
