"""DWG text purge removes rows without changing the schema."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from tools.purge_dwg_text import main


def _make_db(path: Path) -> None:
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE documents (doc_id TEXT PRIMARY KEY);
        CREATE TABLE dwg_text_documents (
            doc_id TEXT PRIMARY KEY REFERENCES documents(doc_id) ON DELETE CASCADE,
            status TEXT
        );
        CREATE TABLE dwg_text_units (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            doc_id TEXT,
            clean_text TEXT
        );
        CREATE VIRTUAL TABLE dwg_text_fts USING fts5(clean_text, doc_id UNINDEXED);
        CREATE TRIGGER dwg_text_units_delete_fts
        AFTER DELETE ON dwg_text_units
        BEGIN
            DELETE FROM dwg_text_fts WHERE rowid = OLD.id;
        END;
        INSERT INTO documents VALUES ('d1');
        INSERT INTO dwg_text_documents VALUES ('d1', 'ok');
        INSERT INTO dwg_text_units(doc_id, clean_text)
        VALUES ('d1', 'alpha'), ('d1', 'beta'), ('d1', 'gamma');
        INSERT INTO dwg_text_fts(rowid, clean_text, doc_id)
        SELECT id, clean_text, doc_id FROM dwg_text_units;
        """
    )
    conn.commit()
    conn.close()


def _counts(path: Path) -> dict[str, int]:
    conn = sqlite3.connect(path)
    try:
        return {
            table: int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            for table in ("dwg_text_documents", "dwg_text_units", "dwg_text_fts")
        }
    finally:
        conn.close()


def test_dry_run_does_not_delete(tmp_path: Path) -> None:
    db = tmp_path / "dds.db"
    _make_db(db)
    assert main(["--db", str(db)]) == 0
    assert _counts(db) == {
        "dwg_text_documents": 1,
        "dwg_text_units": 3,
        "dwg_text_fts": 3,
    }


def test_apply_clears_dwg_tables_and_keeps_schema(tmp_path: Path) -> None:
    db = tmp_path / "dds.db"
    _make_db(db)
    conn = sqlite3.connect(db)
    before = conn.execute(
        "SELECT type, name, COALESCE(sql, '') FROM sqlite_master ORDER BY type, name"
    ).fetchall()
    conn.close()

    assert main(["--db", str(db), "--apply", "--yes", "--no-vacuum"]) == 0
    assert _counts(db) == {
        "dwg_text_documents": 0,
        "dwg_text_units": 0,
        "dwg_text_fts": 0,
    }

    conn = sqlite3.connect(db)
    after = conn.execute(
        "SELECT type, name, COALESCE(sql, '') FROM sqlite_master ORDER BY type, name"
    ).fetchall()
    trigger = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='trigger' AND name='dwg_text_units_delete_fts'"
    ).fetchone()
    conn.close()
    assert after == before
    assert trigger and "AFTER DELETE ON dwg_text_units" in trigger[0]
