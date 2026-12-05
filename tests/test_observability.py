"""Observability: метрики и алерты."""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from dds_web.observability import AlertThresholds, collect_metrics, parse_thresholds


def test_parse_thresholds_and_invalid() -> None:
    assert parse_thresholds({}).backup_max_age_hours == 36
    assert (
        parse_thresholds(
            {"observability": {"disk_free_min_mb": 1, "scan_stale_minutes": 2}}
        ).scan_stale_minutes
        == 2
    )
    with pytest.raises(ValueError):
        parse_thresholds({"observability": []})


def test_collect_metrics_alerts(tmp_path) -> None:
    db = tmp_path / "dds.db"
    db.write_bytes(b"x" * 10)
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "dds.log").write_text("x" * 20, encoding="utf-8")
    old_backup = tmp_path / "backups" / "old.db.xz"
    old_backup.parent.mkdir()
    old_backup.write_bytes(b"x")
    old_mtime = time.time() - 48 * 3600
    import os

    os.utime(old_backup, (old_mtime, old_mtime))
    scan = SimpleNamespace(
        phase=SimpleNamespace(value="primary"),
        status=SimpleNamespace(value="running"),
        total_files=100,
        processed_files=10,
        indexed_files=10,
        duplicate_files=0,
        skipped_files=0,
        error_files=0,
        stage="extracting",
        elapsed_seconds=3600.0,
        rate_files_per_second=1.0,
        eta_seconds=90.0,
        current_file="x.pdf",
        progress_percent=10.0,
    )
    metrics = collect_metrics(
        active_db_path=str(db),
        original_db_path=str(db),
        config_path=str(tmp_path / "config.json"),
        log_directory=str(logs),
        scan_status=scan,
        database_health={"documents": 1, "schema_version": 16, "quick_check": "ok"},
        backup_candidates=[{"path": str(old_backup), "mtime": old_mtime, "size_bytes": 1}],
        scan_error_stats={"rows_total": 2},
        thresholds=AlertThresholds(
            disk_free_min_mb=1,
            backup_max_age_hours=24,
            scan_stale_minutes=30,
        ),
    )
    codes = {item["code"] for item in metrics["alerts"]}
    assert "backup_stale" in codes
    assert "scan_long_running" in codes
    assert metrics["errors"]["rows_total"] == 2
    assert metrics["logs"]["size_bytes"] == 20


def test_collect_metrics_missing_backup(tmp_path) -> None:
    metrics = collect_metrics(
        active_db_path=str(tmp_path / "x.db"),
        original_db_path=str(tmp_path / "x.db"),
        config_path=str(tmp_path / "c.json"),
        log_directory=str(tmp_path / "logs"),
        scan_status=None,
        database_health=None,
        backup_candidates=[],
        scan_error_stats=None,
        thresholds=AlertThresholds(disk_free_min_mb=0),
    )
    assert any(item["code"] == "backup_missing" for item in metrics["alerts"])


def test_collect_metrics_runtime_alerts(tmp_path) -> None:
    metrics = collect_metrics(
        active_db_path=str(tmp_path / "x.db"),
        original_db_path=str(tmp_path / "x.db"),
        config_path=str(tmp_path / "c.json"),
        log_directory=str(tmp_path / "logs"),
        scan_status=None,
        database_health=None,
        backup_candidates=[],
        scan_error_stats=None,
        thresholds=AlertThresholds(disk_free_min_mb=0),
        event_bus_stats={"dropped_events_total": 1, "subscriber_gap_total": 2},
        pool_stats={"timeouts_total": 1},
        query_latency={"p95_ms": 500.0},
        tag_index_stats={"last_refresh": {"status": "error", "error": "boom"}},
    )
    codes = {item["code"] for item in metrics["alerts"]}
    assert {"event_bus_dropped", "event_bus_gap", "db_pool_timeout", "query_latency_high", "tag_index_error"} <= codes
    assert metrics["event_bus"]["dropped_events_total"] == 1
