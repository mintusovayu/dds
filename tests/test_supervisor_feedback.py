"""Supervisor public status exposes actionable, non-sensitive progress."""

from __future__ import annotations

import time
from pathlib import Path

from dds_web.bootstrap.startup_status import write_startup_status
from dds_web.bootstrap.supervisor import SupervisorState


def test_public_snapshot_reports_startup_progress(tmp_path: Path) -> None:
    status = tmp_path / "status.json"
    write_startup_status(
        status,
        phase="database",
        message="backup: сжатие базы xz — 42%",
        stage="compression",
        progress=42.0,
        bytes_done=420,
        bytes_total=1000,
    )
    state = SupervisorState(status, 1)
    snapshot = state.public_snapshot()
    assert snapshot["phase"] == "database"
    assert snapshot["progress"] == 42.0
    assert snapshot["stage"] == "compression"
    assert "42%" in snapshot["message"]
    assert snapshot["bytes_total"] == 1000
    assert snapshot["age_seconds"] is not None
    assert "log_tail" not in snapshot
    assert "action_result" not in snapshot


def test_public_snapshot_reports_action_progress_without_result(tmp_path: Path) -> None:
    state = SupervisorState(tmp_path / "status.json", 1)
    state.action = "backup"
    state.action_started_at = time.monotonic() - 10
    state.update_action_progress("compression", 50, 100)
    snapshot = state.public_snapshot()
    assert snapshot["action"] == "backup"
    assert snapshot["action_progress"] == 50.0
    assert snapshot["action_stage"] == "compression"
    assert snapshot["action_eta_seconds"] == 10.0
    assert "action_result" not in snapshot
