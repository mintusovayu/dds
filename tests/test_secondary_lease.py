"""Only one process may execute the secondary phase."""

from __future__ import annotations

import threading

from dds_core.application.scan.scan_orchestrator import ScanOrchestrator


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
    obj._secondary_lock = threading.Lock()
    obj._secondary_lease = _Lease()
    obj._secondary_lease.acquired = True
    obj._current_correlation_id = "c"
    obj._rd_directory = ""
    called = {"value": False}

    def locked():
        called["value"] = True
        return {}

    obj._run_secondary_locked = locked  # type: ignore[method-assign]
    assert obj.run_secondary_scans() == {}
    assert called["value"] is False
    assert obj._secondary_lease.released == 0


def test_secondary_releases_lease_after_run() -> None:
    obj = object.__new__(ScanOrchestrator)
    obj._secondary_lock = threading.Lock()
    obj._secondary_lease = _Lease()
    obj._current_correlation_id = "c"
    obj._rd_directory = ""
    obj._run_secondary_locked = lambda: {"ok": 1}  # type: ignore[method-assign]
    assert obj.run_secondary_scans() == {"ok": 1}
    assert obj._secondary_lease.released == 1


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
