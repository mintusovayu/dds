"""Phase E end-to-end: native DWG -> schema32 -> FTS."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter

ROOT = Path(__file__).resolve().parents[2]
BINARY = Path(os.environ.get("DDS_DWG_EXTRACTOR_BIN", ROOT / ".dwg-research/target/release/dds-dwg-extract"))
DWG = ROOT / ".dwg-samples/1800-0000-220-LST-002-0_NATIVE.dwg"
PDF = ROOT / ".dwg-samples/pdf/1800-0000-220-LST-002-0.pdf"


@pytest.mark.skipif(not BINARY.is_file() or not DWG.is_file() or not PDF.is_file(), reason="DWG/PDF corpus not available")
def test_index_job_populates_units_and_fts(tmp_path: Path) -> None:
    rd = tmp_path / "rd"
    rd.mkdir()
    native = rd / "native.dwg"
    pdf = rd / "doc.pdf"
    native.write_bytes(DWG.read_bytes())
    pdf.write_bytes(PDF.read_bytes())
    db_path = tmp_path / "index.db"
    db = SQLiteAdapter(str(db_path))
    try:
        DatabaseManager(db).ensure_all()
        db.execute_write(
            "INSERT INTO documents(doc_id,file_path,file_hash,file_size,page_count,"
            "indexed_at,last_modified) VALUES (?,?,?,?,?,datetime('now'),datetime('now'))",
            ("doc-1", "doc.pdf", "a" * 64, pdf.stat().st_size, 1),
        )
        db.execute_write(
            "INSERT INTO document_native_files(doc_id,file_path,extension,file_size,"
            "match_kind,confidence,updated_at) VALUES (?,?,?,?,?,?,datetime('now'))",
            ("doc-1", "native.dwg", ".dwg", native.stat().st_size, "exact", 1.0),
        )
    finally:
        db.close()
    completed = subprocess.run(
        [
            str(ROOT / ".venv/bin/python"),
            str(ROOT / "tools/dwg_text_index.py"),
            "--db", str(db_path),
            "--rd-directory", str(rd),
            "--binary", str(BINARY),
            "--cache-dir", str(tmp_path / "cache"),
        ],
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT)},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    db = SQLiteAdapter(str(db_path))
    try:
        assert db.execute("SELECT COUNT(*) FROM dwg_text_units")[0][0] > 0
        assert db.execute("SELECT COUNT(*) FROM dwg_text_fts")[0][0] > 0
    finally:
        db.close()
