"""Maintenance lock must not delete a live lock or release another owner's lock."""

from __future__ import annotations

import json
import os
from pathlib import Path

from dds_core.infrastructure.maintenance_lock import (
    STALE_SECONDS,
    acquire,
    inspect_lock,
    release,
)


def _age(path: Path, seconds: int) -> None:
    old = path.stat().st_mtime - seconds
    os.utime(path, (old, old))


def test_release_does_not_delete_another_owner(tmp_path: Path) -> None:
    path = acquire(tmp_path, "backup")
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["token"] = "another-owner"
    path.write_text(json.dumps(payload), encoding="utf-8")

    release(path)

    assert path.is_file()


def test_live_stale_lock_is_not_stolen(tmp_path: Path) -> None:
    path = acquire(tmp_path, "restore")
    _age(path, STALE_SECONDS + 60)
    try:
        assert inspect_lock(tmp_path) is not None
        assert path.is_file()
    finally:
        release(path)


def test_dead_stale_lock_is_reclaimed(tmp_path: Path) -> None:
    path = tmp_path / ".dds_maintenance.lock"
    path.write_text(
        json.dumps(
            {
                "command": "backup",
                "pid": 999_999_999,
                "token": "dead",
                "started_at": 0,
            }
        ),
        encoding="utf-8",
    )
    _age(path, STALE_SECONDS + 60)

    assert inspect_lock(tmp_path) is None
    assert not path.exists()


def test_acquire_after_stale_dead_lock(tmp_path: Path) -> None:
    path = tmp_path / ".dds_maintenance.lock"
    path.write_text(
        json.dumps({"command": "backup", "pid": 999_999_999, "token": "dead"}),
        encoding="utf-8",
    )
    _age(path, STALE_SECONDS + 60)

    lock = acquire(tmp_path, "restore")
    try:
        assert inspect_lock(tmp_path) is not None
    finally:
        release(lock)
    assert not path.exists()
