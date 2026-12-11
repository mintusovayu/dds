"""Атомарность и идемпотентность миграций схемы."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from dds_core.infrastructure.database import (
    _SCHEMA_TQR_REGISTRY_ENTRIES_V12,
    CURRENT_SCHEMA_VERSION,
    DatabaseManager,
)
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter


@pytest.fixture
def v12_db(tmp_path: Path) -> Iterator[SQLiteAdapter]:
    adapter = SQLiteAdapter(str(tmp_path / "v12.db"))
    try:
        DatabaseManager(adapter).ensure_core_schema()
        adapter.execute_write("DROP TABLE IF EXISTS tqr_resolutions")
        adapter.execute_write("DROP TABLE IF EXISTS tqr_registry_entries")
        adapter.execute_write(_SCHEMA_TQR_REGISTRY_ENTRIES_V12)
        adapter.execute_write("DELETE FROM schema_version")
        adapter.execute_write(
            "INSERT INTO schema_version(version, applied_at, description) "
            "VALUES (12, datetime('now'), 'test v12')"
        )
        yield adapter
    finally:
        adapter.close()


def _columns(adapter: SQLiteAdapter, table: str) -> set[str]:
    return {str(row[1]) for row in adapter.execute(f"PRAGMA table_info({table})")}


def _tables(adapter: SQLiteAdapter) -> set[str]:
    return {
        str(row[0]) for row in adapter.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }


def test_failed_migration_is_rolled_back(v12_db: SQLiteAdapter, monkeypatch) -> None:
    manager = DatabaseManager(v12_db)
    original = v12_db.execute_write_many

    def fail(*args, **kwargs):
        raise RuntimeError("simulated crash during migration")

    monkeypatch.setattr(v12_db, "execute_write_many", fail)
    with pytest.raises(RuntimeError):
        manager.migrate()

    assert manager.get_schema_version() == 12
    assert "tqr_resolutions" not in _tables(v12_db)
    assert "customer_resolution" not in _columns(v12_db, "tqr_registry_entries")

    monkeypatch.setattr(v12_db, "execute_write_many", original)
    manager.migrate()
    assert manager.get_schema_version() == CURRENT_SCHEMA_VERSION
    assert "tqr_resolutions" in _tables(v12_db)


def test_partially_added_column_is_skipped(v12_db: SQLiteAdapter) -> None:
    v12_db.execute_write(
        "ALTER TABLE tqr_registry_entries ADD COLUMN customer_resolution TEXT NOT NULL DEFAULT ''"
    )
    manager = DatabaseManager(v12_db)
    manager.migrate()
    assert manager.get_schema_version() == CURRENT_SCHEMA_VERSION
    columns = _columns(v12_db, "tqr_registry_entries")
    assert {"customer_resolution", "as_resolution"} <= columns
