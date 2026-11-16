"""Тесты post-scan инвариантов (tools/scan_invariants.py)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from dds_core.domain.index_plan import DocumentIndexPlan, PageRecord
from dds_core.domain.models import ScanMetrics
from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_index_writer import SqliteIndexWriter
from dds_core.infrastructure.sqlite_scan_metrics_repository import (
    SqliteScanMetricsRepository,
)
from tools.scan_invariants import verify_database


@pytest.fixture
def db(tmp_path: Path) -> Iterator[SQLiteAdapter]:
    adapter = SQLiteAdapter(str(tmp_path / "invariants.db"))
    try:
        DatabaseManager(adapter).ensure_all()
        yield adapter
    finally:
        adapter.close()


def _plan(doc_id: str, file_hash: str, file_path: str) -> DocumentIndexPlan:
    return DocumentIndexPlan(
        doc_id=doc_id,
        file_path=file_path,
        file_hash=file_hash,
        file_size=10,
        last_modified="2026-01-01T00:00:00+00:00",
        page_count=1,
        indexed_at="2026-01-01T00:00:01+00:00",
        pages=(PageRecord(0, "text", "text"),),
    )


def _scan_with_metric(db: SQLiteAdapter, indexed: int = 1) -> int:
    scan_id = db.execute_write_returning_id(
        "INSERT INTO scan_state "
        "(phase, status, started_at, total_files, processed_files, errors) "
        "VALUES ('primary', 'completed', '2026-01-01T00:00:00+00:00', 1, 1, 0)"
    )
    repo = SqliteScanMetricsRepository(db)
    repo.record_many(
        [
            ScanMetrics(
                scan_id=scan_id,
                stage="total",
                duration_ms=1.0,
                files=1,
                processed_files=1,
                indexed_files=indexed,
                skipped_files=0,
                duplicate_files=0,
                errors=0,
            )
        ]
    )
    return scan_id


def test_valid_database_passes(db: SQLiteAdapter, tmp_path: Path) -> None:
    """Согласованная БД проходит все инварианты."""
    SqliteIndexWriter(db).write_plan(_plan("d1", "h1", "a.pdf"))
    scan_id = _scan_with_metric(db)
    results = verify_database(tmp_path / "invariants.db", scan_id)
    assert [item for item in results if not item.ok] == []


def test_duplicate_path_fails(db: SQLiteAdapter, tmp_path: Path) -> None:
    """Два документа с одинаковым путём нарушают инвариант."""
    writer = SqliteIndexWriter(db)
    writer.write_plan(_plan("d1", "h1", "a.pdf"))
    writer.write_plan(_plan("d2", "h2", "a.pdf"))
    scan_id = _scan_with_metric(db)

    results = verify_database(tmp_path / "invariants.db", scan_id)
    failed = {item.name for item in results if not item.ok}
    assert "unique_paths" in failed
