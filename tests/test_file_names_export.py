"""Экспорт имён и SHA-256 в отдельную SQLite-базу."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from dds_core.domain.index_plan import DocumentIndexPlan, PageRecord
from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_file_names_exporter import (
    SqliteFileNamesExporter,
)
from dds_core.infrastructure.sqlite_index_writer import SqliteIndexWriter


@pytest.fixture
def db(tmp_path: Path) -> Iterator[SQLiteAdapter]:
    adapter = SQLiteAdapter(str(tmp_path / "dds.db"))
    try:
        DatabaseManager(adapter).ensure_all()
        yield adapter
    finally:
        adapter.close()


def test_export_file_names(tmp_path: Path, db: SQLiteAdapter) -> None:
    writer = SqliteIndexWriter(db)
    for i, name in enumerate(("a.pdf", "b.pdf")):
        writer.write_plan(
            DocumentIndexPlan(
                doc_id=f"d{i}",
                file_path=name,
                file_hash=f"hash{i}",
                file_size=10,
                last_modified="2026-01-01T00:00:00+00:00",
                page_count=1,
                indexed_at="2026-01-01T00:00:00+00:00",
                pages=(PageRecord(0, "text", "text"),),
            )
        )
    exporter = SqliteFileNamesExporter(db, output_directory=tmp_path)
    path, count = exporter.export()
    assert count == 2
    assert Path(path).is_file()
    conn = sqlite3.connect(path)
    try:
        columns = [row[1] for row in conn.execute("PRAGMA table_info(file_names)")]
        rows = conn.execute(
            "SELECT file_name, file_hash FROM file_names ORDER BY file_name"
        ).fetchall()
    finally:
        conn.close()
    assert columns == ["file_name", "file_hash"]
    assert rows == [("a.pdf", "hash0"), ("b.pdf", "hash1")]


def _doc(doc_id: str, name: str) -> DocumentIndexPlan:
    return DocumentIndexPlan(
        doc_id=doc_id,
        file_path=name,
        file_hash="hash-" + doc_id,
        file_size=10,
        last_modified="2026-01-01T00:00:00+00:00",
        page_count=1,
        indexed_at="2026-01-01T00:00:00+00:00",
        pages=(PageRecord(0, "text", "text"),),
    )


def test_empty_database_exports_empty_table(tmp_path: Path, db: SQLiteAdapter) -> None:
    exporter = SqliteFileNamesExporter(db, output_directory=tmp_path / "out")
    path, count = exporter.export()
    assert count == 0
    conn = sqlite3.connect(path)
    try:
        columns = [row[1] for row in conn.execute("PRAGMA table_info(file_names)")]
        rows = conn.execute("SELECT * FROM file_names").fetchall()
    finally:
        conn.close()
    assert columns == ["file_name", "file_hash"]
    assert rows == []


def test_repeat_export_replaces_old_rows(tmp_path: Path, db: SQLiteAdapter) -> None:
    writer = SqliteIndexWriter(db)
    writer.write_plan(_doc("d1", "old.pdf"))
    exporter = SqliteFileNamesExporter(db, output_directory=tmp_path)
    assert exporter.export()[1] == 1
    db.execute_write("DELETE FROM documents")
    writer.write_plan(_doc("d2", "new.pdf"))
    path, count = exporter.export()
    assert count == 1
    conn = sqlite3.connect(path)
    try:
        rows = conn.execute("SELECT file_name FROM file_names").fetchall()
    finally:
        conn.close()
    assert rows == [("new.pdf",)]


def test_uncommitted_writer_is_not_visible(tmp_path: Path, db: SQLiteAdapter) -> None:
    """Read-side экспорт видит только committed snapshot."""
    path = tmp_path / "dds.db"
    SqliteIndexWriter(db).write_plan(_doc("d1", "committed.pdf"))
    exporter = SqliteFileNamesExporter(db, output_directory=tmp_path / "out")

    writer_conn = sqlite3.connect(str(path), timeout=5)
    try:
        writer_conn.execute("BEGIN IMMEDIATE")
        writer_conn.execute(
            "INSERT OR REPLACE INTO documents "
            "(doc_id, file_path, file_hash, file_size, page_count, "
            " indexed_at, last_modified, cached_size, cached_mtime) "
            "VALUES ('d2','uncommitted.pdf','hash-d2',10,1,"
            "'2026-01-01T00:00:00+00:00','2026-01-01T00:00:00+00:00',10,"
            "'2026-01-01T00:00:00+00:00')"
        )
        assert exporter.count() == 1
        uncommitted_path, uncommitted_count = exporter.export()
        assert uncommitted_count == 1
        check = sqlite3.connect(uncommitted_path)
        try:
            assert check.execute("SELECT file_name FROM file_names").fetchall() == [
                ("committed.pdf",)
            ]
        finally:
            check.close()
        writer_conn.commit()
    finally:
        writer_conn.close()
    assert exporter.count() == 2


def test_missing_table_returns_error(tmp_path: Path) -> None:
    raw = tmp_path / "empty.db"
    raw.touch()
    adapter = SQLiteAdapter(str(raw), read_connections=1)
    try:
        exporter = SqliteFileNamesExporter(adapter, output_directory=tmp_path / "out")
        with pytest.raises(sqlite3.OperationalError):
            exporter.export()
    finally:
        adapter.close()


def test_unwritable_output_directory_returns_error(tmp_path: Path, db: SQLiteAdapter) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory", encoding="utf-8")
    exporter = SqliteFileNamesExporter(db, output_directory=blocker)
    with pytest.raises((FileExistsError, NotADirectoryError, OSError)):
        exporter.export()


def test_export_lock_rejects_parallel_call(tmp_path: Path, db: SQLiteAdapter) -> None:
    exporter = SqliteFileNamesExporter(db, output_directory=tmp_path)
    assert exporter._lock.acquire(blocking=False)
    try:
        with pytest.raises(RuntimeError, match="уже выполняется"):
            exporter.export()
    finally:
        exporter._lock.release()


def test_offline_cli_export(tmp_path: Path, db: SQLiteAdapter) -> None:
    """CLI работает без запущенного приложения."""
    import subprocess
    import sys

    SqliteIndexWriter(db).write_plan(_doc("d1", "offline.pdf"))
    db_path = tmp_path / "dds.db"
    out_dir = tmp_path / "cli-out"
    result = subprocess.run(
        [
            sys.executable,
            "tools/export_file_names.py",
            "--db",
            str(db_path),
            "--output-dir",
            str(out_dir),
        ],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    output = Path(result.stdout.split("\t")[0])
    assert output.is_file()
    conn = sqlite3.connect(output)
    try:
        assert conn.execute("SELECT file_name FROM file_names").fetchall() == [("offline.pdf",)]
    finally:
        conn.close()


def test_default_export_directory_prefers_dds_base(tmp_path: Path, db: SQLiteAdapter) -> None:
    """При наличии dds_base/ экспорт по умолчанию идёт туда."""
    program = tmp_path / "program"
    (program / "dds_base").mkdir(parents=True)
    exporter = SqliteFileNamesExporter(db)
    exporter._program_root = program
    assert exporter._default_directory() == program / "dds_base"
