"""Контракты новых событий и mapping логирования."""

from __future__ import annotations

from dds_core.domain.events import (
    BackgroundTaskFailed,
    DatabaseDegraded,
    DatabaseRecovered,
)
from dds_core.infrastructure.logging_subscriber import default_level_mapping


def test_background_task_failed_contract() -> None:
    event = BackgroundTaskFailed(
        task="native_files",
        error_type="OSError",
        error_message="boom",
    )
    data = event.to_dict()
    assert data["event_type"] == "background_task.failed"
    assert data["task"] == "native_files"
    assert data["error_message"] == "boom"


def test_database_state_events_contract() -> None:
    degraded = DatabaseDegraded(
        reason="corrupt",
        active_path="/recovery.db",
        original_path="/original.db",
    )
    assert degraded.to_dict()["event_type"] == "db.degraded"
    recovered = DatabaseRecovered(original_path="/original.db", backup_path="/backup.db")
    assert recovered.to_dict()["event_type"] == "db.recovered"


def test_logging_mapping_covers_new_events_and_not_search() -> None:
    mapping = default_level_mapping()
    assert mapping["background_task.failed"]
    assert mapping["db.degraded"]
    assert mapping["db.recovered"]
    assert "search.performed" not in mapping
