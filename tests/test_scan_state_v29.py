"""Schema v29: scan owner, heartbeat and stale recovery."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from dds_core.infrastructure.database import CURRENT_SCHEMA_VERSION, DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_scan_state_repository import (
    SqliteScanStateRepository,
)


def _repo(tmp_path: Path) -> tuple[SQLiteAdapter, SqliteScanStateRepository]:
    db = SQLiteAdapter(str(tmp_path / "scan.db"))
    DatabaseManager(db).ensure_all()
    return db, SqliteScanStateRepository(db)


def test_scan_state_has_owner_heartbeat_and_cancel(tmp_path: Path) -> None:
    db, repo = _repo(tmp_path)
    try:
        scan_id = repo.create_scan("primary", "2026-01-01T00:00:00+00:00", owner_id="worker-1")
        meta = repo.last_scan_meta()
        assert meta is not None
        assert meta[0] == scan_id
        assert meta[1] == "running"
        assert meta[2] == "worker-1"
        assert meta[5] == "2026-01-01T00:00:00+00:00"

        repo.touch_scan(scan_id, "2026-01-01T00:01:00+00:00")
        repo.request_cancel(scan_id)
        meta = repo.last_scan_meta()
        assert meta is not None
        assert meta[3] == "2026-01-01T00:01:00+00:00"
        assert meta[4] == 1
    finally:
        db.close()


def test_stale_recovery_does_not_interrupt_live_scan(tmp_path: Path) -> None:
    db, repo = _repo(tmp_path)
    try:
        live = repo.create_scan("primary", "2026-01-01T00:00:00+00:00", owner_id="live")
        stale = repo.create_scan("primary", "2025-01-01T00:00:00+00:00", owner_id="stale")
        repo.touch_scan(live, datetime.now(UTC).isoformat())
        cutoff = (datetime.now(UTC) - timedelta(seconds=120)).isoformat()
        count = repo.interrupt_stale_running(datetime.now(UTC).isoformat(), cutoff)
        assert count == 1
        rows = {
            int(row[0]): str(row[1])
            for row in db.execute("SELECT scan_id, status FROM scan_state")
        }
        assert rows[live] == "running"
        assert rows[stale] == "interrupted"
    finally:
        db.close()


def test_v28_to_v29_migration_adds_scan_owner_columns(tmp_path: Path) -> None:
    db = SQLiteAdapter(str(tmp_path / "v28.db"))
    try:
        db.execute_write(
            "CREATE TABLE schema_version (version INTEGER NOT NULL, "
            "applied_at TEXT NOT NULL, description TEXT)"
        )
        db.execute_write(
            "INSERT INTO schema_version VALUES (28, datetime('now'), 'test v28')"
        )
        db.execute_write(
            "CREATE TABLE scan_state ("
            "scan_id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "phase TEXT NOT NULL DEFAULT 'primary', "
            "status TEXT NOT NULL DEFAULT 'idle', "
            "started_at TEXT NOT NULL DEFAULT '', "
            "completed_at TEXT NOT NULL DEFAULT '', "
            "total_files INTEGER NOT NULL DEFAULT 0, "
            "processed_files INTEGER NOT NULL DEFAULT 0, "
            "current_file TEXT NOT NULL DEFAULT '', "
            "errors INTEGER NOT NULL DEFAULT 0)"
        )
        DatabaseManager(db).ensure_all()
        columns = {
            str(row[1]) for row in db.execute("PRAGMA table_info(scan_state)")
        }
        assert {"owner_id", "heartbeat_at", "cancel_requested", "state_version"} <= columns
        assert db.execute("SELECT MAX(version) FROM schema_version")[0][0] == CURRENT_SCHEMA_VERSION
    finally:
        db.close()
