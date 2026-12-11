"""Этап 1 сканирования: обход каталога и заполнение очереди."""

from __future__ import annotations

import asyncio
import logging
import time
from concurrent.futures import Executor
from dataclasses import dataclass
from typing import Any

from ...domain import config
from ...domain.event_bus import IEventBus
from ...domain.models import ScanStatus
from ...domain.repositories import IScanStateRepository
from ...domain.scanning import IScanner
from ..async_utils import run_blocking_in_executor
from ..progress_tracker import ScanProgressTracker
from ..timeout_guard import run_with_timeout
from .scan_queue import QUEUE_SENTINEL, put_or_cancel

_logger = logging.getLogger("dds.scan_pipeline")


@dataclass(frozen=True)
class DirectoryScanResult:
    files: list[str]
    scanned_paths: set[str]
    duration_ms: float


class DirectoryScanProducer:
    """Выполняет обход каталога и отправляет пути в file queue."""

    def __init__(
        self,
        scanner: IScanner,
        executor: Executor | None,
        event_bus: IEventBus,
        tracker: ScanProgressTracker,
        max_hash_workers: int,
        scan_state_repository: IScanStateRepository | None,
    ) -> None:
        self._scanner = scanner
        self._scan_executor = executor
        self._event_bus = event_bus
        self._tracker = tracker
        self._scan_state_repository = scan_state_repository
        self._max_hash_workers = max_hash_workers

    async def produce(
        self,
        rd_directory: str,
        scan_id: int,
        file_queue: asyncio.Queue[Any],
        cancel_event: asyncio.Event | None,
    ) -> DirectoryScanResult | None:
        dir_scan_started = time.monotonic()
        try:
            files = await run_with_timeout(
                run_blocking_in_executor(
                    self._scan_executor,
                    self._scanner.scan_directory,
                    rd_directory,
                ),
                operation="scan.directory_scan",
                event_bus=self._event_bus,
                context=rd_directory,
                recovery_action="Сканирование каталога прервано.",
            )
        except TimeoutError:
            self._tracker.set_status(ScanStatus.ERROR)
            if cancel_event is not None:
                cancel_event.set()
            return None

        if config.SCAN_SORT_FILES:
            files.sort()
        scanned_paths = {
            self._scanner.get_relative_path(file_path, rd_directory) for file_path in files
        }
        _logger.info(
            "Обход каталога завершён: %d файлов за %.2f с",
            len(files),
            time.monotonic() - dir_scan_started,
        )
        duration_ms = (time.monotonic() - dir_scan_started) * 1000
        self._tracker.set_total_files(len(files))
        self._tracker.set_stage("hashing")
        self._tracker.publish_throttled(scan_id, "hashing", force=True)

        if self._scan_state_repository is not None:
            await run_blocking_in_executor(
                self._scan_executor,
                self._scan_state_repository.set_total_files,
                scan_id,
                len(files),
            )

        for file_path in files:
            if not await put_or_cancel(file_queue, file_path, cancel_event):
                return None
        for _ in range(self._max_hash_workers):
            if not await put_or_cancel(file_queue, QUEUE_SENTINEL, cancel_event):
                return None
        return DirectoryScanResult(files, scanned_paths, duration_ms)
