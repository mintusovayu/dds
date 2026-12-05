"""Тесты репозитория метрик и миграции v9 (ADR-011).

Проверяют:

1. запись/чтение/удаление ``scan_metrics``;
2. соблюдение FK ``scan_id → scan_state``;
3. миграцию v8 → v9: расширение ``scan_errors`` и создание
   ``scan_metrics``.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from dds_core.domain.models import ScanMetrics
from dds_core.infrastructure.database import (
    CURRENT_SCHEMA_VERSION,
    DatabaseManager,
)
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_scan_metrics_repository import (
    SqliteScanMetricsRepository,
)


@pytest.fixture
def db(tmp_path: Path) -> Iterator[SQLiteAdapter]:
    """Временная БД с актуальной схемой."""
    adapter = SQLiteAdapter(str(tmp_path / "metrics.db"))
    try:
        DatabaseManager(adapter).ensure_all()
        yield adapter
    finally:
        adapter.close()


def _new_scan(db: SQLiteAdapter) -> int:
    return db.execute_write_returning_id(
        "INSERT INTO scan_state (phase, status, started_at) "
        "VALUES ('primary', 'running', '2026-01-01T00:00:00+00:00')"
    )


def test_record_list_delete_metrics(db: SQLiteAdapter) -> None:
    """Метрики записываются, читаются и удаляются по сканированию."""
    repo = SqliteScanMetricsRepository(db)
    scan_id = _new_scan(db)

    inserted = repo.record_many(
        [
            ScanMetrics(
                scan_id=scan_id,
                stage="hashing",
                duration_ms=12.5,
                files=10,
                errors=1,
            ),
            ScanMetrics(
                scan_id=scan_id,
                stage="total",
                duration_ms=100.0,
                files=10,
                errors=1,
                bytes=4096,
                avg_file_ms=8.0,
                p50_file_ms=7.0,
                p95_file_ms=12.0,
                p99_file_ms=20.0,
                max_file_ms=25.0,
                processed_files=10,
                indexed_files=8,
                skipped_files=1,
                duplicate_files=1,
                bytes_read=1000,
                bytes_written=800,
                config='{"commit_interval": 500}',
            ),
        ]
    )

    assert inserted == 2
    assert repo.count_by_scan(scan_id) == 2
    metrics = repo.list_by_scan(scan_id)
    assert [m.stage for m in metrics] == ["hashing", "total"]
    assert metrics[1].bytes == 4096
    assert metrics[1].p95_file_ms == pytest.approx(12.0)
    assert metrics[1].p99_file_ms == pytest.approx(20.0)
    assert metrics[1].max_file_ms == pytest.approx(25.0)
    assert metrics[1].processed_files == 10
    assert metrics[1].indexed_files == 8
    assert metrics[1].skipped_files == 1
    assert metrics[1].duplicate_files == 1
    assert metrics[1].bytes_read == 1000
    assert metrics[1].bytes_written == 800
    assert metrics[1].config == '{"commit_interval": 500}'
    assert metrics[0].created_at  # datetime('now')

    assert repo.delete_by_scan(scan_id) == 2
    assert repo.count_by_scan(scan_id) == 0


def test_metrics_fk_requires_scan_state(db: SQLiteAdapter) -> None:
    """Метрика с несуществующим scan_id отклоняется."""
    repo = SqliteScanMetricsRepository(db)
    with pytest.raises(sqlite3.IntegrityError):
        repo.record_many([ScanMetrics(scan_id=999_999, stage="total", duration_ms=1.0)])


def test_migration_v8_to_v10(tmp_path: Path) -> None:
    """v8 → v10: расширяет scan_errors и создаёт scan_metrics v2."""
    path = tmp_path / "v8.db"
    conn = sqlite3.connect(str(path))
    conn.executescript(
        """
        CREATE TABLE schema_version (
            version INTEGER NOT NULL,
            applied_at TEXT NOT NULL,
            description TEXT
        );
        CREATE TABLE documents (
            doc_id TEXT PRIMARY KEY
        );
        CREATE TABLE scan_state (
            scan_id INTEGER PRIMARY KEY AUTOINCREMENT,
            phase TEXT NOT NULL DEFAULT 'primary',
            status TEXT NOT NULL DEFAULT 'idle',
            started_at TEXT NOT NULL DEFAULT '',
            completed_at TEXT NOT NULL DEFAULT '',
            total_files INTEGER NOT NULL DEFAULT 0,
            processed_files INTEGER NOT NULL DEFAULT 0,
            current_file TEXT NOT NULL DEFAULT '',
            errors INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE scan_errors (
            error_id INTEGER PRIMARY KEY AUTOINCREMENT,
            scan_id INTEGER NOT NULL,
            doc_id TEXT,
            file_path TEXT NOT NULL,
            stage TEXT NOT NULL,
            error_code TEXT NOT NULL,
            message TEXT NOT NULL DEFAULT '',
            occurred_at TEXT NOT NULL,
            FOREIGN KEY (scan_id) REFERENCES scan_state(scan_id) ON DELETE CASCADE
        );
        INSERT INTO schema_version (version, applied_at, description)
        VALUES (8, datetime('now'), 'v8');
        """
    )
    conn.commit()
    conn.close()

    db = SQLiteAdapter(str(path))
    try:
        DatabaseManager(db).migrate()
        version = db.execute("SELECT MAX(version) FROM schema_version")[0][0]
        columns = {row[1] for row in db.execute("PRAGMA table_info(scan_errors)")}
        assert int(version) == CURRENT_SCHEMA_VERSION
        assert {
            "page_number",
            "error_type",
            "attempt",
            "duration_ms",
            "file_size",
        } <= columns
        assert db.table_exists("scan_metrics")
        metric_columns = {row[1] for row in db.execute("PRAGMA table_info(scan_metrics)")}
        assert {
            "p99_file_ms",
            "max_file_ms",
            "processed_files",
            "indexed_files",
            "skipped_files",
            "duplicate_files",
            "bytes_read",
            "bytes_written",
            "config",
        } <= metric_columns
    finally:
        db.close()
