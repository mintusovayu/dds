"""Only one process may execute the secondary phase."""

from __future__ import annotations

import threading

from dds_core.application.scan.scan_orchestrator import ScanOrchestrator
from dds_core.application.scan.scan_secondary import SecondaryScanCoordinator
from dds_core.application.secondary_scan_service import SecondaryScanResult


class _FakeService:
    def run(self, correlation_id: str, rd_directory: str) -> SecondaryScanResult:
        _ = rd_directory
        return SecondaryScanResult(
            scan_id=1, correlation_id=correlation_id, module_results={"ok": 1}
        )

    def required(self) -> bool:
        return False


class _Lease:
    def __init__(self) -> None:
        self.acquired = False
        self.released = 0

    def acquire(self) -> bool:
        if self.acquired:
            return False
        self.acquired = True
        return True

    def release(self) -> None:
        self.acquired = False
        self.released += 1


def test_secondary_skips_when_lease_is_held() -> None:
    obj = object.__new__(ScanOrchestrator)
    coordinator = object.__new__(SecondaryScanCoordinator)
    coordinator._lock = threading.Lock()
    coordinator._lease = _Lease()
    coordinator._lease.acquired = True
    coordinator._active = False
    coordinator._service = None
    coordinator._required_lock = threading.Lock()
    coordinator._required_at = 0.0
    obj._secondary = coordinator
    obj._current_correlation_id = "c"
    obj._current_scan_id = 0
    obj._rd_directory = ""
    obj._document_relation_service = None

    assert obj.run_secondary_scans() == {}
    assert coordinator._lease.released == 0


def test_secondary_releases_lease_after_run() -> None:
    obj = object.__new__(ScanOrchestrator)
    coordinator = object.__new__(SecondaryScanCoordinator)
    coordinator._lock = threading.Lock()
    coordinator._lease = _Lease()
    coordinator._active = False
    coordinator._required_lock = threading.Lock()
    coordinator._required_at = 0.0
    coordinator._required_value = False
    coordinator._service = _FakeService()
    obj._secondary = coordinator
    obj._current_correlation_id = "c"
    obj._current_scan_id = 0
    obj._rd_directory = ""
    obj._document_relation_service = None
    assert obj.run_secondary_scans() == {"ok": 1}
    assert coordinator._lease.released == 1


def test_file_secondary_lease_is_exclusive(tmp_path) -> None:
    from dds_web.bootstrap.leader_lease import FileLeaderLease

    path = tmp_path / "secondary.lock"
    first = FileLeaderLease(path)
    second = FileLeaderLease(path)
    assert first.acquire() is True
    assert second.acquire() is False
    first.release()
    assert second.acquire() is True
    second.release()
