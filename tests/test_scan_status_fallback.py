"""Восстановление детального статуса последнего скана из scan_metrics."""

from __future__ import annotations

from dds_core.application.scan.scan_status_service import ScanStatusService
from dds_core.infrastructure.sqlite_scan_state_repository import (
    SqliteScanStateRepository,
)


class _Db:
    def execute(self, query: str, params: tuple = ()) -> list[tuple]:
        if "FROM scan_state" in query:
            return [
                (
                    7,
                    "primary",
                    "completed",
                    100,
                    100,
                    "",
                    2,
                )
            ]
        if "FROM scan_metrics" in query:
            assert params == (7,)
            return [(90, 8, 1, 1, 50000.0)]
        raise AssertionError(query)


def test_fallback_uses_metrics_details() -> None:
    service = ScanStatusService(
        SqliteScanStateRepository(_Db())  # type: ignore[arg-type]
    )

    status = service.get_status(None, None)

    assert status.status.value == "completed"
    assert status.total_files == 100
    assert status.processed_files == 100
    assert status.indexed_files == 90
    assert status.duplicate_files == 8
    assert status.skipped_files == 1
    assert status.error_files == 1
    assert status.elapsed_seconds == 50.0


class _EventStore:
    def max_id(self) -> int:
        return 10

    def fetch_after(self, cursor: int, limit: int = 100):
        assert cursor == 0 and limit == 300
        return [
            (
                10,
                "scan.progress",
                {
                    "scan_id": 7,
                    "phase": "primary",
                    "status": "running",
                    "total_files": 100,
                    "processed_files": 42,
                    "current_file": "a.pdf",
                    "indexed_files": 40,
                    "duplicate_files": 2,
                    "skipped_files": 0,
                    "error_files": 0,
                    "stage": "extracting",
                    "elapsed_seconds": 12.5,
                    "rate_files_per_second": 3.36,
                    "eta_seconds": 17.2,
                },
            )
        ]


def test_event_store_progress_wins_over_live_state() -> None:
    from datetime import UTC, datetime

    class _LiveDb:
        def execute(self, query: str, params: tuple = ()):
            if "owner_id" in query:
                now = datetime.now(UTC).isoformat()
                return [(7, "running", "worker", now, 0, now)]
            if "FROM scan_state" in query:
                return [(7, "primary", "running", 100, 0, "", 0)]
            if "FROM scan_metrics" in query:
                return []
            raise AssertionError(query)

        def last_scan_meta(self):
            now = datetime.now(UTC).isoformat()
            return (7, "running", "worker", now, 0, now)

    service = ScanStatusService(
        SqliteScanStateRepository(_LiveDb()),  # type: ignore[arg-type]
        _EventStore(),  # type: ignore[arg-type]
    )
    status = service.get_status(None, None)
    assert status.status.value == "running"
    assert status.total_files == 100
    assert status.processed_files == 42
    assert status.current_file == "a.pdf"
    assert status.stage == "extracting"
    assert status.eta_seconds == 17.2


def test_stale_running_state_is_not_reported_as_live() -> None:
    from datetime import UTC, datetime, timedelta

    class _StaleDb:
        def execute(self, query: str, params: tuple = ()):
            if "owner_id" in query:
                old = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
                return [(7, "running", "dead", old, 0, old)]
            if "FROM scan_state" in query:
                return [(7, "primary", "running", 100, 0, "", 0)]
            if "FROM scan_metrics" in query:
                return []
            raise AssertionError(query)

        def last_scan_meta(self):
            old = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
            return (7, "running", "dead", old, 0, old)

    service = ScanStatusService(
        SqliteScanStateRepository(_StaleDb()),  # type: ignore[arg-type]
        _EventStore(),  # type: ignore[arg-type]
    )
    status = service.get_status(None, None)
    assert status.status.value == "interrupted"
    assert status.stage == "stale"
