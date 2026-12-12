"""Single-flight для тяжёлого расчёта index/status."""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from dds_core.application.index_status_service import IndexStatusService
from dds_core.application.scan.scan_orchestrator import ScanOrchestrator
from dds_core.domain.models import IndexState, IndexStatus


def test_concurrent_refresh_calculates_once() -> None:
    orchestrator = object.__new__(ScanOrchestrator)
    service = IndexStatusService(None, None, None, None)  # type: ignore[arg-type]
    orchestrator._admin = SimpleNamespace(
        refresh_index_status=service.refresh_index_status,
        get_cached_index_status=service.get_cached_index_status,
    )
    calls = 0
    calls_lock = threading.Lock()

    def calculate(_rd: str) -> IndexStatus:
        nonlocal calls
        with calls_lock:
            calls += 1
        time.sleep(0.2)
        return IndexStatus(
            state=IndexState.FULLY_INDEXED,
            total_files_in_directory=10,
            indexed_files=10,
            message="ok",
        )

    service._calculate_index_status = calculate  # type: ignore[method-assign,assignment]
    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(
            pool.map(
                lambda _: orchestrator.admin.refresh_index_status("/tmp", force=True),
                range(12),
            )
        )
    assert calls == 1
    assert all(result.indexed_files == 10 for result in results)


def test_cached_status_avoids_recalculation() -> None:
    orchestrator = object.__new__(ScanOrchestrator)
    service = IndexStatusService(None, None, None, None)  # type: ignore[arg-type]
    orchestrator._admin = SimpleNamespace(get_cached_index_status=service.get_cached_index_status)
    cached = IndexStatus(
        state=IndexState.FULLY_INDEXED,
        total_files_in_directory=1,
        indexed_files=1,
        message="cached",
    )
    service._index_status_cache = cached
    service._index_status_at = time.monotonic()
    assert orchestrator.admin.get_cached_index_status("/tmp").message == "cached"
