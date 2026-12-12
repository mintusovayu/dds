"""Recovery-режим при недоступной/несовместимой БД."""

from __future__ import annotations

import os
from pathlib import Path

from dds_core.infrastructure.database import (
    CURRENT_SCHEMA_VERSION,
    DatabaseManager,
)
from dds_core.infrastructure.database_diagnostics import inspect_database
from dds_core.infrastructure.database_recovery import configure_recovery, make_recovery_db_path
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from run import _preflight_database


def test_recovery_path_is_separate(tmp_path: Path) -> None:
    original = tmp_path / "dds.db"
    original.write_bytes(b"x")
    path = Path(make_recovery_db_path(str(original)))
    assert path != original
    assert path.parent == tmp_path


def test_configure_recovery_sets_env(tmp_path: Path, monkeypatch) -> None:
    for key in (
        "DDS_DB_PATH_OVERRIDE",
        "DDS_ORIGINAL_DB_PATH",
        "DDS_DB_DEGRADED_REASON",
        "DDS_RECOVERY_SOURCE",
        "DDS_RECOVERY_EMPTY",
    ):
        monkeypatch.setenv(key, "")
    path = configure_recovery(str(tmp_path / "bad.db"), "test")
    assert os.environ["DDS_DB_PATH_OVERRIDE"] == path
    assert os.environ["DDS_ORIGINAL_DB_PATH"].endswith("bad.db")
    assert os.environ["DDS_DB_DEGRADED_REASON"] == "test"
    assert os.environ["DDS_RECOVERY_EMPTY"] == "1"


def test_configure_recovery_without_backup_allows_empty_start(tmp_path: Path, monkeypatch) -> None:
    keys = (
        "DDS_DB_PATH_OVERRIDE",
        "DDS_ORIGINAL_DB_PATH",
        "DDS_DB_DEGRADED_REASON",
        "DDS_RECOVERY_SOURCE",
        "DDS_RECOVERY_EMPTY",
    )
    previous = {key: os.environ.get(key) for key in keys}
    try:
        recovery = configure_recovery(str(tmp_path / "missing.db"), "corrupt")
        assert Path(recovery).parent == tmp_path
        assert Path(recovery).exists() is False
        assert os.environ["DDS_RECOVERY_EMPTY"] == "1"
        assert "DDS_RECOVERY_SOURCE" not in os.environ
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def test_inspect_corrupt_database(tmp_path: Path) -> None:
    path = tmp_path / "corrupt.db"
    path.write_bytes(b"not sqlite" * 100)
    info = inspect_database(str(path))
    assert info["exists"] is True
    assert info["error"]


def test_preflight_corrupt_returns_failure(tmp_path: Path) -> None:
    path = tmp_path / "corrupt.db"
    path.write_bytes(b"not sqlite" * 100)
    result = _preflight_database({"db_path": str(path)})
    assert result["ok"] is False
    assert result["error"]


def test_preflight_future_returns_failure(tmp_path: Path) -> None:
    path = tmp_path / "future.db"
    adapter = SQLiteAdapter(str(path))
    try:
        DatabaseManager(adapter).ensure_all()
        adapter.execute_write("DELETE FROM schema_version")
        adapter.execute_write(
            "INSERT INTO schema_version(version, applied_at, description) "
            "VALUES (?, datetime('now'), 'future')",
            (CURRENT_SCHEMA_VERSION + 1,),
        )
    finally:
        adapter.close()
    result = _preflight_database({"db_path": str(path)})
    assert result["ok"] is False


def test_configure_recovery_uses_latest_backup(tmp_path: Path, monkeypatch) -> None:
    original = tmp_path / "dds.db"
    original.write_bytes(b"bad")
    backups = tmp_path / "backups"
    backups.mkdir()
    good = backups / "good.db"
    adapter = SQLiteAdapter(str(good))
    try:
        DatabaseManager(adapter).ensure_all()
    finally:
        adapter.close()
    for key in (
        "DDS_DB_PATH_OVERRIDE",
        "DDS_ORIGINAL_DB_PATH",
        "DDS_DB_DEGRADED_REASON",
        "DDS_RECOVERY_SOURCE",
        "DDS_RECOVERY_EMPTY",
    ):
        monkeypatch.setenv(key, "")
    recovery = configure_recovery(str(original), "test")
    try:
        assert Path(recovery).is_file()
        assert os.environ["DDS_RECOVERY_SOURCE"] == str(good)
        conn = __import__("sqlite3").connect(recovery)
        try:
            assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 0
        finally:
            conn.close()
    finally:
        Path(recovery).unlink(missing_ok=True)


def test_restore_preserves_corrupt_original(tmp_path: Path) -> None:
    from dds_core.infrastructure.database_recovery import restore_from_backup

    original = tmp_path / "dds.db"
    original.write_bytes(b"bad")
    backup = tmp_path / "backup.db"
    adapter = SQLiteAdapter(str(backup))
    try:
        DatabaseManager(adapter).ensure_all()
    finally:
        adapter.close()
    result = restore_from_backup(str(original), str(backup))
    assert result["restored"] is True
    assert Path(result["preserved_original"]).read_bytes() == b"bad"
    assert original.is_file()
    assert inspect_database(str(original), deep=True)["quick_check"] == "ok"


def test_compressed_backup_roundtrip(tmp_path: Path) -> None:
    from dds_core.infrastructure.database_backup import create_compressed_backup, materialize_source

    source = tmp_path / "source.db"
    adapter = SQLiteAdapter(str(source))
    try:
        DatabaseManager(adapter).ensure_all()
        adapter.execute_write(
            "INSERT INTO documents (doc_id,file_path,file_hash,file_size,"
            "page_count,indexed_at,last_modified) "
            "VALUES ('d','a.pdf','h',1,1,'','')"
        )
    finally:
        adapter.close()
    meta = create_compressed_backup(str(source), str(tmp_path / "backups"))
    assert Path(meta["backup"]).is_file()
    materialized = tmp_path / "materialized.db"
    materialize_source(meta["backup"], str(materialized))
    info = inspect_database(str(materialized), deep=True)
    assert info["quick_check"] == "ok"
    assert info["documents"] == 1


def test_backup_metadata_checksum_and_ratio(tmp_path: Path) -> None:
    from dds_core.infrastructure.database_backup import (
        create_compressed_backup,
        verify_backup_file,
    )

    source = tmp_path / "source.db"
    adapter = SQLiteAdapter(str(source))
    try:
        DatabaseManager(adapter).ensure_all()
    finally:
        adapter.close()
    meta = create_compressed_backup(str(source), str(tmp_path / "backups"))
    assert meta["sha256"]
    assert meta["source_size_bytes"] > 0
    assert meta["size_bytes"] > 0
    assert meta["compression_ratio"] > 0
    assert meta["quick_check"] == "ok"
    assert verify_backup_file(meta["backup"])["sha256"] == meta["sha256"]


def test_backup_checksum_detects_tamper(tmp_path: Path) -> None:
    from dds_core.infrastructure.database_backup import (
        create_compressed_backup,
        verify_backup_file,
    )

    source = tmp_path / "source.db"
    adapter = SQLiteAdapter(str(source))
    try:
        DatabaseManager(adapter).ensure_all()
    finally:
        adapter.close()
    meta = create_compressed_backup(str(source), str(tmp_path / "backups"))
    backup = Path(meta["backup"])
    backup.write_bytes(backup.read_bytes() + b"tamper")
    import pytest

    with pytest.raises(ValueError, match="SHA-256"):
        verify_backup_file(backup)


def test_backup_refuses_insufficient_space(tmp_path: Path, monkeypatch) -> None:
    from dds_core.infrastructure import database_backup

    source = tmp_path / "source.db"
    source.write_bytes(b"x" * 1024)
    monkeypatch.setattr(
        database_backup.shutil,
        "disk_usage",
        lambda _path: __import__("collections").namedtuple("Usage", "total used free")(
            10**9, 10**9, 1
        ),
    )
    import pytest

    with pytest.raises(OSError, match="Недостаточно места"):
        database_backup.create_compressed_backup(str(source), str(tmp_path / "b"))


def test_prune_backups_keeps_latest(tmp_path: Path) -> None:
    from dds_core.infrastructure.database_backup import prune_backups

    directory = tmp_path / "backups"
    directory.mkdir()
    paths = []
    for index in range(4):
        path = directory / f"dds_backup_2026010{index}_000000.db.xz"
        path.write_bytes(b"x")
        Path(str(path) + ".json").write_text("{}", encoding="utf-8")
        paths.append(path)
    removed = prune_backups(directory, keep=2)
    assert len(removed) == 2
    assert all(not path.exists() for path in paths[:2])
    assert paths[2].exists()
    assert paths[3].exists()


def test_restore_removes_state_sidecars_but_preserves_auth(tmp_path: Path) -> None:
    from dds_core.infrastructure.database_recovery import restore_from_backup

    original = tmp_path / "dds.db"
    adapter = SQLiteAdapter(str(original))
    try:
        DatabaseManager(adapter).ensure_all()
    finally:
        adapter.close()
    backup = tmp_path / "backup.db"
    adapter = SQLiteAdapter(str(backup))
    try:
        DatabaseManager(adapter).ensure_all()
    finally:
        adapter.close()
    sidecars = [
        Path(f"{original}.scan_events.sqlite"),
        Path(f"{original}.scan_commands.sqlite"),
        Path(str(original) + "-wal"),
        Path(str(original) + "-shm"),
    ]
    for path in sidecars:
        path.write_bytes(b"stale")
    auth = Path(f"{original}.auth.sqlite")
    auth.write_bytes(b"users")
    result = restore_from_backup(str(original), str(backup))
    assert all(not path.exists() for path in sidecars)
    assert auth.exists()
    assert result["foreign_key_violations"] == 0
    assert result["removed_sidecars"]


def test_restore_rejects_tampered_checksum(tmp_path: Path) -> None:
    from dds_core.infrastructure.database_backup import create_compressed_backup
    from dds_core.infrastructure.database_recovery import restore_from_backup

    source = tmp_path / "source.db"
    adapter = SQLiteAdapter(str(source))
    try:
        DatabaseManager(adapter).ensure_all()
    finally:
        adapter.close()
    meta = create_compressed_backup(str(source), str(tmp_path / "backups"))
    backup = Path(meta["backup"])
    backup.write_bytes(backup.read_bytes() + b"tamper")
    original = tmp_path / "original.db"
    original.write_bytes(b"original")
    import pytest

    with pytest.raises(ValueError, match="SHA-256"):
        restore_from_backup(str(original), str(backup))
    assert original.read_bytes() == b"original"


def test_fast_inspect_skips_expensive_table_counts(tmp_path: Path) -> None:
    """Быстрый health не считает многомиллионные page_text/FTS."""
    path = tmp_path / "fast.db"
    adapter = SQLiteAdapter(str(path))
    try:
        DatabaseManager(adapter).ensure_all()
    finally:
        adapter.close()
    fast = inspect_database(str(path))
    deep = inspect_database(str(path), deep=True)
    assert "documents" in fast
    assert "page_text" not in fast
    assert "fts_rows" not in fast
    assert "native_files" not in fast
    assert deep["page_text"] == 0
    assert deep["fts_rows"] == 0


def test_inspect_database_reads_only_signature(tmp_path: Path, monkeypatch) -> None:
    """Health не должен читать весь файл БД ради 16-байтной сигнатуры."""
    path = tmp_path / "header-only.db"
    adapter = SQLiteAdapter(str(path))
    try:
        DatabaseManager(adapter).ensure_all()
    finally:
        adapter.close()

    def _fail_read_bytes(self: Path) -> bytes:
        raise AssertionError("inspect_database must not read the whole DB")

    monkeypatch.setattr(Path, "read_bytes", _fail_read_bytes)
    info = inspect_database(str(path))
    assert info["error"] == ""
    assert info["header"].startswith("SQLite format 3")


def test_candidates_ignore_unrelated_db_in_root(tmp_path: Path) -> None:
    """Активная/тестовая БД в корне не должна считаться backup."""
    from dds_core.infrastructure.database_recovery import list_backup_candidates

    original = tmp_path / "dds.db"
    adapter = SQLiteAdapter(str(original))
    try:
        DatabaseManager(adapter).ensure_all()
    finally:
        adapter.close()
    unrelated = tmp_path / "stage2_db.pre-v20.db"
    adapter = SQLiteAdapter(str(unrelated))
    try:
        DatabaseManager(adapter).ensure_all()
    finally:
        adapter.close()

    assert list_backup_candidates(str(original)) == []


def test_backup_lock_blocks_concurrent_writer(tmp_path: Path) -> None:
    from dds_core.infrastructure.database_backup import create_compressed_backup

    source = tmp_path / "source.db"
    adapter = SQLiteAdapter(str(source))
    try:
        DatabaseManager(adapter).ensure_all()
    finally:
        adapter.close()
    backups = tmp_path / "backups"
    backups.mkdir()
    lock = tmp_path / ".dds_maintenance.lock"
    lock.write_text("other-process", encoding="ascii")

    import pytest

    with pytest.raises(RuntimeError, match="maintenance command already running"):
        create_compressed_backup(str(source), str(backups))
    lock.unlink()
    meta = create_compressed_backup(str(source), str(backups))
    assert Path(meta["backup"]).is_file()
    assert not lock.exists()


def test_preflight_missing_db_does_not_require_backup(tmp_path: Path) -> None:
    result = _preflight_database({"db_path": str(tmp_path / "dds.db")})
    assert result["ok"] is True


def test_restore_is_blocked_while_backup_runs(tmp_path: Path) -> None:
    from dds_core.domain.maintenance import MaintenanceBusyError
    from dds_core.infrastructure.database_backup import create_compressed_backup
    from dds_core.infrastructure.database_recovery import restore_from_backup
    from dds_core.infrastructure.maintenance_lock import acquire, release

    source = tmp_path / "source.db"
    adapter = SQLiteAdapter(str(source))
    try:
        DatabaseManager(adapter).ensure_all()
    finally:
        adapter.close()
    backup = create_compressed_backup(str(source), str(tmp_path / "backups"))
    lock = acquire(tmp_path, "backup")
    try:
        import pytest

        with pytest.raises(MaintenanceBusyError, match="backup"):
            restore_from_backup(str(source), str(backup["backup"]))
    finally:
        release(lock)


def test_backup_is_blocked_while_restore_runs(tmp_path: Path) -> None:
    from dds_core.domain.maintenance import MaintenanceBusyError
    from dds_core.infrastructure.database_backup import create_compressed_backup
    from dds_core.infrastructure.maintenance_lock import acquire, release

    source = tmp_path / "source.db"
    adapter = SQLiteAdapter(str(source))
    try:
        DatabaseManager(adapter).ensure_all()
    finally:
        adapter.close()
    lock = acquire(tmp_path, "restore")
    try:
        import pytest

        with pytest.raises(MaintenanceBusyError, match="restore"):
            create_compressed_backup(str(source), str(tmp_path / "backups"))
    finally:
        release(lock)


def test_recovery_env_not_leaked() -> None:
    import os

    assert "DDS_DB_PATH_OVERRIDE" not in os.environ
    assert "DDS_DB_DEGRADED_REASON" not in os.environ


def test_failed_compression_leaves_no_final_artifact(tmp_path: Path, monkeypatch) -> None:
    from dds_core.infrastructure import database_backup

    source = tmp_path / "source.db"
    adapter = SQLiteAdapter(str(source))
    try:
        DatabaseManager(adapter).ensure_all()
    finally:
        adapter.close()
    backups = tmp_path / "backups"
    backups.mkdir()

    def fail(*_args, **_kwargs):
        raise RuntimeError("compression failed")

    monkeypatch.setattr(database_backup, "compress_database", fail)
    import pytest

    with pytest.raises(RuntimeError, match="compression failed"):
        database_backup.create_compressed_backup(str(source), str(backups))
    assert not list(backups.glob("dds_backup_*.xz"))
