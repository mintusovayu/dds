"""Сборка и запись метрик сканирования."""

from __future__ import annotations

import json
from concurrent.futures import Executor
from dataclasses import dataclass

from ...domain import config
from ...domain.models import ScanMetrics, ScanProgress
from ...domain.repositories import IScanMetricsRepository
from ..async_utils import run_blocking_in_executor


@dataclass(frozen=True)
class ScanMetricsSnapshot:
    """Снимок счётчиков конвейера для записи метрик."""

    stage_durations_ms: dict[str, float]
    file_durations_ms: list[float]
    write_durations_ms: list[float]
    total_bytes: int
    hash_to_index: int
    hash_duplicates: int
    hash_skipped: int
    hash_errors: int
    hash_bytes_read: int
    extract_attempted: int
    extract_indexed: int
    extract_errors: int
    write_success: int
    write_failed: int
    write_bytes: int
    queue_wait_ms: list[float]
    process_overhead_ms: list[float]
    textless_with_annotations: int = 0
    textless_without_annotations: int = 0


class ScanMetricsRecorder:
    """Единственная ответственность — сформировать и сохранить метрики."""

    def __init__(
        self,
        repository: IScanMetricsRepository | None,
        executor: Executor | None,
    ) -> None:
        self._repository = repository
        self._scan_executor = executor

    async def record(
        self,
        scan_id: int,
        total_elapsed_ms: float,
        progress: ScanProgress,
        snapshot: ScanMetricsSnapshot,
    ) -> None:
        repository = self._repository
        if repository is None:
            return

        durations = snapshot.file_durations_ms
        avg_ms = sum(durations) / len(durations) if durations else None
        p50_ms = self._percentile(durations, 50)
        p95_ms = self._percentile(durations, 95)
        p99_ms = self._percentile(durations, 99)
        max_ms = max(durations) if durations else None
        hash_processed = (
            snapshot.hash_to_index
            + snapshot.hash_duplicates
            + snapshot.hash_skipped
            + snapshot.hash_errors
        )
        write_processed = snapshot.write_success + snapshot.write_failed
        queue_waits = snapshot.queue_wait_ms
        process_overheads = snapshot.process_overhead_ms
        stage_details = json.dumps(
            {
                "queue_wait_avg_ms": (sum(queue_waits) / len(queue_waits) if queue_waits else None),
                "queue_wait_p95_ms": self._percentile(queue_waits, 95),
                "queue_wait_max_ms": max(queue_waits) if queue_waits else None,
                "process_overhead_avg_ms": (
                    sum(process_overheads) / len(process_overheads) if process_overheads else None
                ),
                "process_overhead_p95_ms": self._percentile(process_overheads, 95),
                "process_overhead_max_ms": (max(process_overheads) if process_overheads else None),
                "textless_with_annotations": snapshot.textless_with_annotations,
                "textless_without_annotations": snapshot.textless_without_annotations,
                "textless_total": (
                    snapshot.textless_with_annotations + snapshot.textless_without_annotations
                ),
            },
            ensure_ascii=False,
        )
        config_snapshot = json.dumps(
            {
                "hash_workers": config.SCAN_HASH_WORKERS,
                "extract_workers": config.SCAN_EXTRACT_WORKERS,
                "scan_executor_workers": config.SCAN_EXECUTOR_MAX_WORKERS,
                "commit_interval": config.SCAN_COMMIT_INTERVAL,
                "batch_size": config.SCAN_BATCH_SIZE,
                "hash_chunk_size": config.HASH_CHUNK_SIZE,
                "sort_files": config.SCAN_SORT_FILES,
                "prefetch": config.HASH_PREFETCH,
                "max_document_pages": config.MAX_DOCUMENT_PAGES,
                "max_document_size_mb": config.MAX_DOCUMENT_SIZE_MB,
            },
            sort_keys=True,
            ensure_ascii=False,
        )
        metrics = [
            ScanMetrics(
                scan_id=scan_id,
                stage="directory_scan",
                duration_ms=snapshot.stage_durations_ms.get("directory_scan", 0.0),
                files=progress.total_files,
                processed_files=progress.total_files,
                config=config_snapshot,
            ),
            ScanMetrics(
                scan_id=scan_id,
                stage="hashing",
                duration_ms=snapshot.stage_durations_ms.get("hashing", 0.0),
                files=progress.total_files,
                processed_files=hash_processed,
                indexed_files=snapshot.hash_to_index,
                skipped_files=snapshot.hash_skipped,
                duplicate_files=snapshot.hash_duplicates,
                errors=snapshot.hash_errors,
                bytes_read=snapshot.hash_bytes_read,
                config=config_snapshot,
            ),
            ScanMetrics(
                scan_id=scan_id,
                stage="extracting",
                duration_ms=snapshot.stage_durations_ms.get("extracting", 0.0),
                files=snapshot.extract_attempted,
                processed_files=snapshot.extract_attempted,
                indexed_files=snapshot.extract_indexed,
                errors=snapshot.extract_errors,
                avg_file_ms=avg_ms,
                p50_file_ms=p50_ms,
                p95_file_ms=p95_ms,
                p99_file_ms=p99_ms,
                max_file_ms=max_ms,
                config=config_snapshot,
                details=stage_details,
            ),
            ScanMetrics(
                scan_id=scan_id,
                stage="writing",
                duration_ms=sum(snapshot.write_durations_ms),
                files=write_processed,
                processed_files=write_processed,
                indexed_files=snapshot.write_success,
                errors=snapshot.write_failed,
                bytes_written=snapshot.write_bytes,
                config=config_snapshot,
            ),
            ScanMetrics(
                scan_id=scan_id,
                stage="total",
                duration_ms=total_elapsed_ms,
                files=progress.total_files,
                processed_files=progress.processed_files,
                indexed_files=progress.indexed_files,
                skipped_files=progress.skipped_files,
                duplicate_files=progress.duplicate_files,
                errors=progress.error_files,
                bytes=snapshot.total_bytes,
                bytes_read=snapshot.hash_bytes_read,
                bytes_written=snapshot.write_bytes,
                avg_file_ms=avg_ms,
                p50_file_ms=p50_ms,
                p95_file_ms=p95_ms,
                p99_file_ms=p99_ms,
                max_file_ms=max_ms,
                config=config_snapshot,
                details=stage_details,
            ),
        ]
        try:
            await run_blocking_in_executor(
                self._scan_executor,
                repository.record_many,
                metrics,
            )
        except Exception as e:
            import logging

            logging.getLogger(__name__).warning("Не удалось записать метрики сканирования: %s", e)

    @staticmethod
    def _percentile(values: list[float], percent: float) -> float | None:
        if not values:
            return None
        ordered = sorted(values)
        index = round((percent / 100.0) * (len(ordered) - 1))
        index = max(0, min(len(ordered) - 1, index))
        return ordered[index]
