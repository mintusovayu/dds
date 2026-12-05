"""SQLite-репозиторий метрик сканирования (ADR-011).

Единственная точка SQL для таблицы ``scan_metrics``. Реализует
доменный контракт ``IScanMetricsRepository``.

Метрики записываются ``ScanPipeline`` в конце сканирования
(best-effort) и читаются через admin-API для анализа
производительности на больших выборках.
"""

from __future__ import annotations

from collections.abc import Sequence

from ..domain.interfaces import IDatabase
from ..domain.models import ScanMetrics

_SQL_INSERT = (
    "INSERT INTO scan_metrics "
    "(scan_id, stage, duration_ms, files, errors, bytes, "
    " avg_file_ms, p50_file_ms, p95_file_ms, p99_file_ms, max_file_ms, "
    " processed_files, indexed_files, skipped_files, duplicate_files, "
    " bytes_read, bytes_written, config, details, created_at) "
    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
    "        COALESCE(NULLIF(?, ''), datetime('now')))"
)

_SQL_SELECT = (
    "SELECT metric_id, scan_id, stage, duration_ms, files, errors, bytes, "
    "avg_file_ms, p50_file_ms, p95_file_ms, p99_file_ms, max_file_ms, "
    "processed_files, indexed_files, skipped_files, duplicate_files, "
    "bytes_read, bytes_written, config, details, created_at "
    "FROM scan_metrics WHERE scan_id = ? "
    "ORDER BY metric_id LIMIT ? OFFSET ?"
)

_SQL_COUNT = "SELECT count(*) FROM scan_metrics WHERE scan_id = ?"

_SQL_DELETE = "DELETE FROM scan_metrics WHERE scan_id = ?"


class SqliteScanMetricsRepository:
    """Реализация ``IScanMetricsRepository`` поверх SQLite."""

    def __init__(self, db: IDatabase) -> None:
        """Инициализирует репозиторий.

        Args:
            db: Абстракция базы данных.
        """
        self._db = db

    def record_many(self, metrics: Sequence[ScanMetrics]) -> int:
        """Записывает пакет метрик в одной транзакции.

        Args:
            metrics: Записи метрик.

        Returns:
            Количество вставленных записей.
        """
        if not metrics:
            return 0
        queries: list[tuple[str, tuple]] = []
        for metric in metrics:
            queries.append(
                (
                    _SQL_INSERT,
                    (
                        metric.scan_id,
                        metric.stage,
                        metric.duration_ms,
                        metric.files,
                        metric.errors,
                        metric.bytes,
                        metric.avg_file_ms,
                        metric.p50_file_ms,
                        metric.p95_file_ms,
                        metric.p99_file_ms,
                        metric.max_file_ms,
                        metric.processed_files,
                        metric.indexed_files,
                        metric.skipped_files,
                        metric.duplicate_files,
                        metric.bytes_read,
                        metric.bytes_written,
                        metric.config,
                        metric.details,
                        metric.created_at,
                    ),
                )
            )
        self._db.execute_write_many(queries)
        return len(queries)

    def list_by_scan(
        self,
        scan_id: int,
        limit: int = 100,
        offset: int = 0,
    ) -> list[ScanMetrics]:
        """Возвращает метрики сканирования постранично."""
        safe_limit = max(1, min(int(limit), 1000))
        safe_offset = max(0, int(offset))
        rows = self._db.execute(
            _SQL_SELECT,
            (scan_id, safe_limit, safe_offset),
        )
        return [_row_to_metric(row) for row in rows]

    def count_by_scan(self, scan_id: int) -> int:
        """Возвращает количество метрик сканирования."""
        rows = self._db.execute(_SQL_COUNT, (scan_id,))
        return int(rows[0][0]) if rows else 0

    def delete_by_scan(self, scan_id: int) -> int:
        """Удаляет метрики сканирования."""
        deleted = self.count_by_scan(scan_id)
        if deleted:
            self._db.execute_write(_SQL_DELETE, (scan_id,))
        return deleted


def _row_to_metric(row: tuple) -> ScanMetrics:
    """Преобразует строку БД в ``ScanMetrics``."""
    return ScanMetrics(
        metric_id=int(row[0]),
        scan_id=int(row[1]),
        stage=str(row[2]),
        duration_ms=float(row[3]),
        files=int(row[4]),
        errors=int(row[5]),
        bytes=int(row[6]),
        avg_file_ms=float(row[7]) if row[7] is not None else None,
        p50_file_ms=float(row[8]) if row[8] is not None else None,
        p95_file_ms=float(row[9]) if row[9] is not None else None,
        p99_file_ms=float(row[10]) if row[10] is not None else None,
        max_file_ms=float(row[11]) if row[11] is not None else None,
        processed_files=int(row[12]),
        indexed_files=int(row[13]),
        skipped_files=int(row[14]),
        duplicate_files=int(row[15]),
        bytes_read=int(row[16]),
        bytes_written=int(row[17]),
        config=str(row[18]),
        details=str(row[19]),
        created_at=str(row[20]),
    )
