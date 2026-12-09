"""Конфигурация batch-записи сканирования."""

from __future__ import annotations

from pathlib import Path

from dds_core.domain import config

WORKER = (
    Path(__file__).resolve().parents[1] / "dds_core" / "application" / "scan" / "scan_extract_worker.py"
).read_text(encoding="utf-8")


def test_scan_batch_size_is_smaller_than_commit_interval() -> None:
    assert 0 < config.SCAN_BATCH_SIZE <= config.SCAN_COMMIT_INTERVAL


def test_extract_worker_flushes_by_batch_size() -> None:
    assert "len(plan_buffer) >= config.SCAN_BATCH_SIZE" in WORKER
