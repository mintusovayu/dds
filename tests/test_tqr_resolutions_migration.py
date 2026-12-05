"""Миграция решений TQR: схема v12 → v13."""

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
def db(tmp_path: Path) -> Iterator[SQLiteAdapter]:
    adapter = SQLiteAdapter(str(tmp_path / "v13.db"))
    try:
        DatabaseManager(adapter).ensure_core_schema()
        # Эмулируем БД v12 без новых таблиц/колонок.
        adapter.execute_write("DROP TABLE tqr_resolutions")
        adapter.execute_write("DROP TABLE tqr_registry_entries")
        adapter.execute_write(_SCHEMA_TQR_REGISTRY_ENTRIES_V12)
        adapter.execute_write("DELETE FROM schema_version")
        adapter.execute_write(
            "INSERT INTO schema_version(version, applied_at, description) "
            "VALUES (12, datetime('now'), 'test v12')"
        )
        yield adapter
    finally:
        adapter.close()


def test_v12_to_v13_adds_resolutions(db: SQLiteAdapter) -> None:
    manager = DatabaseManager(db)
    manager.migrate()
    assert manager.get_schema_version() == CURRENT_SCHEMA_VERSION
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "tqr_resolutions" in tables
    assert "document_native_files" in tables
    columns = {row[1] for row in db.execute("PRAGMA table_info(tqr_registry_entries)")}
    assert {"customer_resolution", "as_resolution"} <= columns
