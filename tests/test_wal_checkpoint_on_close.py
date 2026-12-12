"""Closing the adapter should truncate a checkpointed WAL."""

from __future__ import annotations

from pathlib import Path

from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter


def test_close_checkpoints_wal(tmp_path: Path) -> None:
    path = tmp_path / "wal.db"
    adapter = SQLiteAdapter(str(path))
    DatabaseManager(adapter).ensure_all()
    adapter.execute_write(
        "INSERT INTO documents (doc_id, file_path, file_hash) VALUES (?, ?, ?)",
        ("wal-doc", "wal.pdf", "wal-hash"),
    )
    wal = Path(str(path) + "-wal")
    assert wal.exists()
    adapter.close()
    assert (not wal.exists()) or wal.stat().st_size == 0
