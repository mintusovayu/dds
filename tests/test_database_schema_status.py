"""Проверка версии схемы БД перед запуском."""

from __future__ import annotations

from pathlib import Path

import pytest
from dds_core.infrastructure.database import (
    CURRENT_SCHEMA_VERSION,
    DatabaseManager,
)
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter


def _set_version(db: SQLiteAdapter, version: int) -> None:
    db.execute_write("DELETE FROM schema_version")
    db.execute_write(
        "INSERT INTO schema_version (version, applied_at, description) "
        "VALUES (?, datetime('now'), 'test')",
        (version,),
    )


def test_new_database_is_created(tmp_path: Path) -> None:
    db = SQLiteAdapter(str(tmp_path / "dds.db"))
    try:
        status = DatabaseManager(db).schema_status()
        assert status.state == "new"
        assert status.can_migrate
        assert not status.requires_reindex
    finally:
        db.close()


def test_current_database_is_ok(tmp_path: Path) -> None:
    db = SQLiteAdapter(str(tmp_path / "dds.db"))
    try:
        manager = DatabaseManager(db)
        manager.ensure_all()
        status = manager.schema_status()
        assert status.state == "current"
        assert status.current_version == CURRENT_SCHEMA_VERSION
        assert not status.can_migrate
    finally:
        db.close()


def test_old_supported_database_is_migratable(tmp_path: Path) -> None:
    db = SQLiteAdapter(str(tmp_path / "dds.db"))
    try:
        manager = DatabaseManager(db)
        manager.ensure_all()
        _set_version(db, 11)
        status = manager.schema_status()
        assert status.state == "migratable"
        assert status.can_migrate
        assert not status.requires_reindex
    finally:
        db.close()


def test_future_database_requires_newer_program(tmp_path: Path) -> None:
    db = SQLiteAdapter(str(tmp_path / "dds.db"))
    try:
        manager = DatabaseManager(db)
        manager.ensure_all()
        _set_version(db, CURRENT_SCHEMA_VERSION + 1)
        status = manager.schema_status()
        assert status.state == "future"
        assert status.requires_reindex
        with pytest.raises(RuntimeError, match="индексац"):
            manager.ensure_all()
    finally:
        db.close()


def test_preflight_migrates_old_database(tmp_path: Path) -> None:
    from run import _preflight_database

    path = tmp_path / "dds.db"
    db = SQLiteAdapter(str(path))
    try:
        manager = DatabaseManager(db)
        manager.ensure_all()
        _set_version(db, 11)
    finally:
        db.close()
    _preflight_database({"db_path": str(path)}, assume_yes=True)
    check = SQLiteAdapter(str(path))
    try:
        assert DatabaseManager(check).get_schema_version() == CURRENT_SCHEMA_VERSION
    finally:
        check.close()


def test_empty_index_is_detected(tmp_path: Path) -> None:
    db = SQLiteAdapter(str(tmp_path / "dds.db"))
    try:
        manager = DatabaseManager(db)
        manager.ensure_all()
        assert not manager.index_status().requires_reindex
        db.execute_write(
            "INSERT INTO documents (doc_id, file_path, file_hash, file_size, "
            "page_count, indexed_at, last_modified) "
            "VALUES ('d', 'TQR из OT/1800-1410-214-TQR-001-C.pdf', 'h', 1, 1, '', '')"
        )
        status = manager.index_status()
        assert status.requires_reindex
        assert "повторная индексация" in status.message
    finally:
        db.close()


def test_unknown_schema_with_documents_requires_reindex(tmp_path: Path) -> None:
    db = SQLiteAdapter(str(tmp_path / "dds.db"))
    try:
        manager = DatabaseManager(db)
        manager.ensure_all()
        db.execute_write("DELETE FROM schema_version")
        db.execute_write(
            "INSERT INTO documents (doc_id, file_path, file_hash, file_size, "
            "page_count, indexed_at, last_modified) "
            "VALUES ('d', 'TQR из OT/1800-1410-214-TQR-001-C.pdf', 'h', 1, 1, '', '')"
        )
        status = manager.schema_status()
        assert status.state == "too_old"
        assert status.requires_reindex
    finally:
        db.close()
