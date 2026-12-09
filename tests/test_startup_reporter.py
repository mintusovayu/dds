"""Стартовый репортёр и неинтерактивная миграция."""

from __future__ import annotations

import json
import time
from pathlib import Path

from dds_core.infrastructure.database import CURRENT_SCHEMA_VERSION, DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from run import StartupReporter, _preflight_database


def test_reporter_prints_stages(capsys) -> None:
    reporter = StartupReporter()
    reporter.stage("database", "проверка")
    reporter.stop_heartbeat()
    output = capsys.readouterr().out
    assert "database: проверка" in output
    assert "s]" in output


def test_heartbeat_keeps_actionable_backup_message(tmp_path: Path) -> None:
    status = tmp_path / "startup-status.json"
    reporter = StartupReporter(str(status))
    reporter.stage("database", "backup: сжатие базы xz — 42%")
    reporter.start_heartbeat(interval=0.01)
    time.sleep(0.05)
    reporter.stop_heartbeat()
    payload = json.loads(status.read_text(encoding="utf-8"))
    assert payload["phase"] == "database"
    assert "сжатие базы" in payload["message"]
    assert "heartbeat" not in payload["message"]


def test_migration_progress_callback(tmp_path: Path) -> None:
    path = tmp_path / "migrate.db"
    db = SQLiteAdapter(str(path))
    calls: list[int] = []
    try:
        DatabaseManager(db).ensure_all()
        db.execute_write("DELETE FROM schema_version")
        db.execute_write(
            "INSERT INTO schema_version(version, applied_at, description) "
            "VALUES (15, datetime('now'), 'test')"
        )
        DatabaseManager(db).migrate(progress=lambda version, _detail: calls.append(version))
        assert calls == [16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 33, 34]
        assert DatabaseManager(db).get_schema_version() == CURRENT_SCHEMA_VERSION
    finally:
        db.close()


def test_preflight_auto_does_not_read_stdin(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "auto.db"
    db = SQLiteAdapter(str(path))
    try:
        DatabaseManager(db).ensure_all()
        db.execute_write("DELETE FROM schema_version")
        db.execute_write(
            "INSERT INTO schema_version(version, applied_at, description) "
            "VALUES (15, datetime('now'), 'test')"
        )
    finally:
        db.close()

    def fail_input(*_args, **_kwargs):
        raise AssertionError("input() не должен вызываться в auto-режиме")

    monkeypatch.setattr("builtins.input", fail_input)
    result = _preflight_database({"db_path": str(path)}, migration_mode="auto")
    assert result["ok"] is True
    assert list((tmp_path / "backups").glob("dds_backup_*.db.xz"))


def test_preflight_aborts_migration_when_backup_fails(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "nobackup.db"
    db = SQLiteAdapter(str(path))
    try:
        DatabaseManager(db).ensure_all()
        db.execute_write("DELETE FROM schema_version")
        db.execute_write(
            "INSERT INTO schema_version(version, applied_at, description) "
            "VALUES (15, datetime('now'), 'test')"
        )
    finally:
        db.close()

    def fail_backup(*_args, **_kwargs):
        raise OSError("simulated backup failure")

    monkeypatch.setattr(
        "dds_core.infrastructure.database_backup.create_compressed_backup",
        fail_backup,
    )
    result = _preflight_database({"db_path": str(path)}, migration_mode="auto")
    assert result["ok"] is False
    check = SQLiteAdapter(str(path))
    try:
        assert DatabaseManager(check).get_schema_version() == 15
    finally:
        check.close()
