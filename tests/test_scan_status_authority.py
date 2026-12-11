"""Event fallback must match the authoritative scan id."""

from __future__ import annotations

from dds_core.application.scan.scan_status_service import ScanStatusService


class _State:
    def last_scan_state(self):
        return (2, "primary", "running", 10, 3, "file.pdf", 0)

    def last_scan_metrics(self, _scan_id):
        return None

    def has_documents(self) -> bool:
        return True


class _Store:
    def max_id(self) -> int:
        return 1

    def fetch_after(self, _after: int, _limit: int):
        return [(1, "scan.progress", {"status": "running", "processed_files": 5})]


def test_event_without_scan_id_is_not_used_for_running_state() -> None:
    service = ScanStatusService(_State(), _Store())
    progress = service.get_status(None, None)
    assert progress.status.value == "running"
    # Event without scan_id must not override authoritative scan_state.
    assert progress.processed_files == 3


class _RunningState:
    def last_scan_state(self):
        return (2, "primary", "running", 10, 3, "file.pdf", 0)

    def last_scan_metrics(self, _scan_id):
        return None

    def has_documents(self) -> bool:
        return True


def test_secondary_progress_event_is_used_for_matching_scan() -> None:
    class _Store:
        def max_id(self) -> int:
            return 1

        def fetch_after(self, _after: int, _limit: int):
            return [
                (
                    1,
                    "scan.secondary.progress",
                    {
                        "scan_id": 2,
                        "stage": "metadata_update",
                        "total_documents": 10,
                        "processed_documents": 4,
                    },
                )
            ]

    progress = ScanStatusService(_RunningState(), _Store()).get_status(None, None)
    assert progress.status.value == "running"
    assert progress.phase.value == "secondary"
    assert progress.processed_files == 4


def test_secondary_completed_event_is_used_for_matching_scan() -> None:
    class _Store:
        def max_id(self) -> int:
            return 1

        def fetch_after(self, _after: int, _limit: int):
            return [
                (
                    1,
                    "scan.secondary.completed",
                    {
                        "scan_id": 2,
                        "status": "completed",
                        "total_documents": 10,
                        "processed_documents": 10,
                    },
                )
            ]

    progress = ScanStatusService(_RunningState(), _Store()).get_status(None, None)
    assert progress.status.value == "completed"
    assert progress.phase.value == "secondary"


def test_status_source_is_explicit() -> None:
    service = ScanStatusService(_State(), _Store())
    _progress, source = service.resolve_status(None, None)
    assert source in {"state", "state+events", "last_progress", "events", "idle"}
