"""Restore must preserve WAL/SHM from a corrupt database for manual recovery."""

from __future__ import annotations

from pathlib import Path

from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.database_recovery import restore_from_backup
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter


def test_restore_preserves_wal_and_shm_next_to_corrupt_copy(tmp_path: Path) -> None:
    original = tmp_path / "dds.db"
    original.write_bytes(b"corrupt main")
    Path(str(original) + "-wal").write_bytes(b"wal frames")
    Path(str(original) + "-shm").write_bytes(b"wal index")

    backup = tmp_path / "backup.db"
    adapter = SQLiteAdapter(str(backup))
    try:
        DatabaseManager(adapter).ensure_all()
    finally:
        adapter.close()

    result = restore_from_backup(str(original), str(backup))

    preserved = Path(result["preserved_original"])
    assert preserved.is_file()
    assert preserved.read_bytes() == b"corrupt main"
    assert Path(str(preserved) + "-wal").read_bytes() == b"wal frames"
    assert Path(str(preserved) + "-shm").read_bytes() == b"wal index"
    assert set(result["preserved_sidecars"]) == {
        str(Path(str(preserved) + "-wal")),
        str(Path(str(preserved) + "-shm")),
    }
    assert not Path(str(original) + "-wal").exists()
    assert not Path(str(original) + "-shm").exists()
