"""UNIQUE(file_hash) must be the only file-hash index."""

from __future__ import annotations

from pathlib import Path

from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter


def test_file_hash_index_is_not_redundant(tmp_path: Path) -> None:
    db = SQLiteAdapter(str(tmp_path / "indexes.db"))
    try:
        DatabaseManager(db).ensure_all()
        names = {str(row[1]) for row in db.execute("PRAGMA index_list(documents)")}
        assert "idx_documents_file_hash" not in names
    finally:
        db.close()
