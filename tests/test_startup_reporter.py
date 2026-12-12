"""Стартовый репортёр и неинтерактивная миграция."""

from __future__ import annotations

import json
import time
from pathlib import Path

from dds_core.infrastructure.database import CURRENT_SCHEMA_VERSION, DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_web.bootstrap.startup_status import write_startup_status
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
        assert calls == [
            16,
            17,
            18,
            19,
            20,
            21,
            22,
            23,
            24,
            25,
            26,
            27,
            28,
            29,
            30,
            31,
            33,
            34,
            35,
            36,
            37,
            38,
        ]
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


def test_backup_compression_streams_and_reports_progress(tmp_path: Path) -> None:
    from dds_core.infrastructure.database_backup import compress_database

    source = tmp_path / "source.db"
    source.write_bytes(b"\0" * (16 * 1024 * 1024))
    target = tmp_path / "source.db.xz"
    observed: list[tuple[str, int, int]] = []

    def progress(stage: str, done: int, total: int) -> None:
        observed.append((stage, done, total))
        if stage == "compression" and done:
            assert target.is_file()
            assert target.stat().st_size > 0

    compress_database(str(source), str(target), progress=progress)
    assert observed
    assert observed[-1][1] == observed[-1][2]


def test_backup_compression_timeout(tmp_path: Path) -> None:
    from dds_core.infrastructure.database_backup import compress_database

    source = tmp_path / "source.db"
    source.write_bytes(b"\0" * (4 * 1024 * 1024))
    try:
        compress_database(
            str(source),
            str(tmp_path / "source.db.xz"),
            timeout_seconds=-1,
        )
    except TimeoutError:
        pass
    else:
        raise AssertionError("timeout must abort compression")


def test_structured_status_fields(tmp_path: Path) -> None:
    path = tmp_path / "status.json"
    write_startup_status(
        path,
        phase="database",
        message="backup: сжатие",
        stage="compress",
        progress=42.0,
        bytes_done=42,
        bytes_total=100,
    )
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["stage"] == "compress"
    assert payload["progress"] == 42.0
    assert payload["bytes_done"] == 42
    assert payload["bytes_total"] == 100
