"""Сбор эксплуатационных метрик и алертов DDS."""

from __future__ import annotations

import multiprocessing
import os
import shutil
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class RequestLatencyStats:
    """Потокобезопасная статистика HTTP-запросов."""

    def __init__(self, maxlen: int = 1000) -> None:
        self._samples: deque[tuple[float, str, int]] = deque(maxlen=maxlen)
        self._lock = __import__("threading").Lock()

    def record(self, method: str, path: str, status: int, duration_ms: float) -> None:
        with self._lock:
            self._samples.append((max(0.0, float(duration_ms)), f"{method} {path}", int(status)))

    @staticmethod
    def _percentile(values: list[float], percentile: float) -> float | None:
        if not values:
            return None
        ordered = sorted(values)
        index = min(len(ordered) - 1, max(0, round((len(ordered) - 1) * percentile)))
        return round(ordered[index], 2)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            samples = list(self._samples)
        durations = [item[0] for item in samples]
        errors = sum(1 for item in samples if item[2] >= 500)
        by_path: dict[str, list[float]] = {}
        for duration, path, _status in samples:
            by_path.setdefault(path, []).append(duration)
        return {
            "samples": len(samples),
            "errors": errors,
            "error_rate": round(errors / len(samples), 4) if samples else 0.0,
            "avg_ms": round(sum(durations) / len(durations), 2) if durations else None,
            "p50_ms": self._percentile(durations, 0.50),
            "p95_ms": self._percentile(durations, 0.95),
            "p99_ms": self._percentile(durations, 0.99),
            "max_ms": round(max(durations), 2) if durations else None,
            "paths": {
                path: {
                    "samples": len(values),
                    "avg_ms": round(sum(values) / len(values), 2),
                    "p95_ms": self._percentile(values, 0.95),
                }
                for path, values in sorted(by_path.items())[:20]
            },
        }


@dataclass(frozen=True)
class AlertThresholds:
    disk_free_min_mb: int = 1024
    backup_max_age_hours: int = 36
    scan_stale_minutes: int = 30
    query_p95_max_ms: int = 300
    pool_timeouts_max: int = 0
    event_bus_dropped_max: int = 0


def parse_thresholds(config: dict[str, Any]) -> AlertThresholds:
    raw = config.get("observability", {})
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ValueError("observability должен быть объектом.")
    try:
        return AlertThresholds(
            disk_free_min_mb=int(raw.get("disk_free_min_mb", 1024)),
            backup_max_age_hours=int(raw.get("backup_max_age_hours", 36)),
            scan_stale_minutes=int(raw.get("scan_stale_minutes", 30)),
            query_p95_max_ms=int(raw.get("query_p95_max_ms", 300)),
            pool_timeouts_max=int(raw.get("pool_timeouts_max", 0)),
            event_bus_dropped_max=int(raw.get("event_bus_dropped_max", 0)),
        )
    except (TypeError, ValueError) as exc:
        raise ValueError("observability thresholds должны быть целыми.") from exc


def _file_size(path: str) -> int:
    try:
        return Path(path).stat().st_size if Path(path).is_file() else 0
    except OSError:
        return 0


def _dir_size_and_age(path: str) -> tuple[int, float | None]:
    directory = Path(path)
    if not directory.is_dir():
        return 0, None
    total = 0
    newest: float | None = None
    try:
        for entry in directory.rglob("*"):
            if not entry.is_file():
                continue
            try:
                stat = entry.stat()
            except OSError:
                continue
            total += stat.st_size
            newest = stat.st_mtime if newest is None else max(newest, stat.st_mtime)
    except OSError:
        pass
    return total, newest


def _scan_dict(progress: Any) -> dict[str, Any]:
    if progress is None:
        return {}
    keys = (
        "phase",
        "status",
        "total_files",
        "processed_files",
        "indexed_files",
        "duplicate_files",
        "skipped_files",
        "error_files",
        "stage",
        "elapsed_seconds",
        "rate_files_per_second",
        "eta_seconds",
        "current_file",
    )
    result: dict[str, Any] = {}
    for key in keys:
        value = getattr(progress, key, None)
        if value is not None and hasattr(value, "value"):
            value = value.value
        result[key] = value
    try:
        result["progress_percent"] = round(float(progress.progress_percent), 2)
    except (AttributeError, TypeError, ValueError):
        result["progress_percent"] = 0.0
    return result


def collect_metrics(
    *,
    active_db_path: str,
    original_db_path: str,
    config_path: str,
    log_directory: str,
    scan_status: Any,
    database_health: dict[str, Any] | None,
    backup_candidates: list[dict[str, Any]],
    scan_error_stats: dict[str, int] | None,
    thresholds: AlertThresholds,
    event_bus_stats: dict[str, int] | None = None,
    sse_event_bus_stats: dict[str, int] | None = None,
    pool_stats: dict[str, Any] | None = None,
    query_latency: dict[str, Any] | None = None,
    tag_index_stats: dict[str, Any] | None = None,
    lease_age_seconds: float | None = None,
    process_metrics: dict[str, Any] | None = None,
) -> dict[str, Any]:
    db = Path(active_db_path)
    now = time.time()
    candidates = sorted(
        backup_candidates,
        key=lambda item: float(item.get("mtime", 0)),
        reverse=True,
    )
    latest_backup = candidates[0] if candidates else None
    backup_age_hours = (
        round((now - float(latest_backup.get("mtime", 0))) / 3600, 2)
        if latest_backup and latest_backup.get("mtime")
        else None
    )
    disk_free = 0
    try:
        disk_free = shutil.disk_usage(db.parent if db.parent.exists() else Path.cwd()).free
    except OSError:
        pass
    log_size, log_newest = _dir_size_and_age(log_directory)
    db_health = database_health or {}
    metrics: dict[str, Any] = {
        "generated_at": now,
        "database": {
            "path": str(db),
            "original_path": original_db_path,
            "exists": db.is_file(),
            "size_bytes": _file_size(str(db)),
            "wal_bytes": _file_size(str(db) + "-wal"),
            "shm_bytes": _file_size(str(db) + "-shm"),
            "schema_version": db_health.get("schema_version"),
            "documents": db_health.get("documents"),
            "fts_rows": db_health.get("fts_rows"),
            "doc_fts_rows": db_health.get("doc_fts_rows"),
            "fts_parity": db_health.get("fts_parity"),
            "quick_check": db_health.get("quick_check") or "not_checked",
            "error": db_health.get("error", ""),
        },
        "disk": {
            "free_bytes": disk_free,
            "free_mb": round(disk_free / (1024 * 1024), 1),
        },
        "scan": {
            **_scan_dict(scan_status),
            "lease_age_seconds": round(lease_age_seconds, 1)
            if lease_age_seconds is not None
            else None,
        },
        "backup": {
            "latest": latest_backup,
            "age_hours": backup_age_hours,
            "count": len(candidates),
        },
        "errors": scan_error_stats or {},
        "event_bus": event_bus_stats or {},
        "sse_event_bus": sse_event_bus_stats or {},
        "db_pool": pool_stats or {},
        "query_latency": query_latency or {},
        "tag_index": tag_index_stats or {},
        "logs": {
            "directory": log_directory,
            "size_bytes": log_size,
            "age_seconds": round(now - log_newest, 1) if log_newest else None,
        },
        "processes": {
            "web_pid": os.getpid(),
            "web_children": len(multiprocessing.active_children()),
            **(process_metrics or {}),
        },
        "config_path": config_path,
    }
    alerts: list[dict[str, str]] = []
    if disk_free and disk_free < thresholds.disk_free_min_mb * 1024 * 1024:
        alerts.append(
            {
                "code": "disk_low",
                "severity": "critical",
                "message": f"Свободно {metrics['disk']['free_mb']} МБ",
            }
        )
    if backup_age_hours is not None and backup_age_hours > thresholds.backup_max_age_hours:
        alerts.append(
            {
                "code": "backup_stale",
                "severity": "warning",
                "message": f"Последний backup {backup_age_hours} ч назад",
            }
        )
    if not candidates:
        alerts.append(
            {
                "code": "backup_missing",
                "severity": "warning",
                "message": "Backup не найден",
            }
        )
    scan = metrics["scan"]
    if (
        scan.get("status") == "running"
        and float(scan.get("elapsed_seconds") or 0) > thresholds.scan_stale_minutes * 60
        and float(scan.get("progress_percent") or 0) < 100
    ):
        alerts.append(
            {
                "code": "scan_long_running",
                "severity": "warning",
                "message": f"Сканирование идёт {scan.get('elapsed_seconds')} с",
            }
        )
    if db_health.get("error"):
        alerts.append(
            {
                "code": "database_error",
                "severity": "critical",
                "message": str(db_health["error"]),
            }
        )
    if db_health.get("fts_parity") is False:
        alerts.append(
            {
                "code": "fts_parity",
                "severity": "critical",
                "message": "FTS/page_text parity mismatch",
            }
        )
    bus = metrics["event_bus"]
    if int(bus.get("dropped_events_total") or 0) > thresholds.event_bus_dropped_max:
        alerts.append(
            {
                "code": "event_bus_dropped",
                "severity": "warning",
                "message": f"Потеряно событий event bus: {bus.get('dropped_events_total')}",
            }
        )
    if int(bus.get("subscriber_gap_total") or 0) > 0:
        alerts.append(
            {
                "code": "event_bus_gap",
                "severity": "warning",
                "message": f"Event bus gaps: {bus.get('subscriber_gap_total')}",
            }
        )
    pool = metrics["db_pool"]
    if int(pool.get("timeouts_total") or 0) > thresholds.pool_timeouts_max:
        alerts.append(
            {
                "code": "db_pool_timeout",
                "severity": "warning",
                "message": f"Read-pool timeouts: {pool.get('timeouts_total')}",
            }
        )
    latency = metrics["query_latency"]
    p95 = latency.get("p95_ms")
    if p95 is not None and float(p95) > thresholds.query_p95_max_ms:
        alerts.append(
            {
                "code": "query_latency_high",
                "severity": "warning",
                "message": f"Query p95 {p95} ms > {thresholds.query_p95_max_ms} ms",
            }
        )
    if tag_index_stats and tag_index_stats.get("last_refresh", {}).get("status") == "error":
        alerts.append(
            {
                "code": "tag_index_error",
                "severity": "warning",
                "message": str(tag_index_stats["last_refresh"].get("error", "")),
            }
        )
    metrics["alerts"] = alerts
    return metrics
