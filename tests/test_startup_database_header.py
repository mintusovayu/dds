"""P0: database preflight must not read the whole DB file."""

from __future__ import annotations

from pathlib import Path

from dds_core.infrastructure.database_diagnostics import read_sqlite_header


def test_read_sqlite_header_does_not_read_whole_file(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "database.db"
    path.write_bytes(b"SQLite format 3\x00" + b"x" * 1024)

    def forbidden_read_bytes(self: Path) -> bytes:
        raise AssertionError("whole database file must not be read")

    monkeypatch.setattr(Path, "read_bytes", forbidden_read_bytes)
    assert read_sqlite_header(path) == b"SQLite format 3\x00"


def test_read_sqlite_header_on_sparse_large_file(tmp_path: Path) -> None:
    path = tmp_path / "large.db"
    with path.open("wb") as stream:
        stream.write(b"SQLite format 3\x00")
    # Sparse file: header-only logical size, no real 14 GB allocation.
    with path.open("r+b") as stream:
        stream.seek(14 * 1024**3)
        stream.write(b"\x00")
    assert read_sqlite_header(path) == b"SQLite format 3\x00"
