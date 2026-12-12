"""Explicit scan state transition matrix."""

from __future__ import annotations

from pathlib import Path

import pytest
from dds_core.domain.models import ScanStatus
from dds_core.domain.scan_state_machine import (
    InvalidScanTransitionError,
    allowed_transitions,
    validate_scan_transition,
)
from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_scan_state_repository import (
    SqliteScanStateRepository,
)


def test_allowed_scan_transition_matrix() -> None:
    validate_scan_transition("idle", "running")
    for terminal in ("completed", "completed_with_errors", "interrupted", "error"):
        validate_scan_transition("running", terminal)
    for status in ScanStatus:
        validate_scan_transition(status, status)
    assert allowed_transitions()["completed"] == frozenset()


def test_terminal_state_cannot_restart_same_scan() -> None:
    with pytest.raises(InvalidScanTransitionError):
        validate_scan_transition("completed", "running")
    with pytest.raises(InvalidScanTransitionError):
        validate_scan_transition("interrupted", "completed")


def test_repository_rejects_illegal_transition(tmp_path: Path) -> None:
    db = SQLiteAdapter(str(tmp_path / "scan.db"))
    DatabaseManager(db).ensure_all()
    try:
        repo = SqliteScanStateRepository(db)
        scan_id = repo.create_scan("primary", "2026-01-01T00:00:00+00:00")
        repo.complete_scan(scan_id, "completed", "2026-01-01T00:01:00+00:00", 1, 1, "", 0)
        with pytest.raises(InvalidScanTransitionError):
            repo.complete_scan(scan_id, "running", "2026-01-01T00:02:00+00:00", 1, 1, "", 0)
        assert (
            db.execute("SELECT status FROM scan_state WHERE scan_id=?", (scan_id,))[0][0]
            == "completed"
        )
    finally:
        db.close()


def test_late_terminal_write_does_not_overwrite_stale_interruption(tmp_path: Path) -> None:
    db = SQLiteAdapter(str(tmp_path / "scan.db"))
    DatabaseManager(db).ensure_all()
    try:
        repo = SqliteScanStateRepository(db)
        scan_id = repo.create_scan("primary", "2026-01-01T00:00:00+00:00")
        repo.complete_scan(scan_id, "interrupted", "2026-01-01T00:01:00+00:00", 1, 1, "", 0)
        repo.complete_scan(scan_id, "completed", "2026-01-01T00:02:00+00:00", 1, 1, "", 0)
        assert (
            db.execute("SELECT status FROM scan_state WHERE scan_id=?", (scan_id,))[0][0]
            == "interrupted"
        )
    finally:
        db.close()
