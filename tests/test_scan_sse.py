"""SSE-поток сканирования: snapshot и cancel-события."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from dds_core.domain.events import (
    EventStreamGap,
    FileProcessingFailed,
    ScanCancelled,
    ScanCancelRequested,
)
from dds_core.domain.models import ScanProgress, ScanStatus
from dds_core.infrastructure.event_bus import AsyncEventBus
from dds_web.context import ScanDeps
from dds_web.routers.scan import scan_progress_sse


def _run(coro):
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def test_sse_snapshot_and_cancellation() -> None:
    async def scenario() -> None:
        bus = AsyncEventBus(max_queue_size=10)
        await bus.start()
        progress = ScanProgress(
            status=ScanStatus.RUNNING,
            total_files=10,
            processed_files=2,
        )
        dummy_task = asyncio.create_task(asyncio.sleep(10))
        executor = ThreadPoolExecutor(max_workers=1)
        deps = ScanDeps(
            api_executor=executor,
            scan_executor=None,
            scan_orchestrator=SimpleNamespace(get_scan_status=lambda: progress),
            search_engine=SimpleNamespace(),
            rd_directory="",
            event_bus=bus,
            scan_error_repository=None,
            scan_metrics_repository=None,
            get_scan_task=lambda: dummy_task,
            set_scan_task=lambda _task: None,
            scan_lock=asyncio.Lock(),
        )

        class Request:
            async def is_disconnected(self) -> bool:
                return False

        response = await scan_progress_sse(Request(), deps=deps)
        iterator = response.body_iterator
        try:
            snapshot = await anext(iterator)
            assert "scan.snapshot" in snapshot
            bus.publish(
                FileProcessingFailed(
                    scan_id=1,
                    file_path="broken.pdf",
                    error_message="hash failed",
                )
            )
            warning = await anext(iterator)
            assert "warning" in warning
            bus.publish(EventStreamGap(dropped=3))
            gap = await anext(iterator)
            assert '"event": "gap"' in gap
            bus.publish(ScanCancelRequested(scan_id=1))
            requested = await anext(iterator)
            assert "scan.cancel_requested" in requested
            bus.publish(ScanCancelled(scan_id=1))
            cancelled = await anext(iterator)
            assert "scan.cancelled" in cancelled
            try:
                await anext(iterator)
            except StopAsyncIteration:
                pass
        finally:
            await iterator.aclose()
            dummy_task.cancel()
            try:
                await dummy_task
            except asyncio.CancelledError:
                pass
            executor.shutdown(wait=True)
            await bus.stop()

    _run(scenario())


def test_sse_replays_last_event_id() -> None:
    from concurrent.futures import ThreadPoolExecutor
    from types import SimpleNamespace

    from dds_core.domain.models import ScanPhase, ScanProgress, ScanStatus
    from dds_core.infrastructure.event_bus import AsyncEventBus
    from dds_web.context import ScanDeps
    from dds_web.routers.scan import scan_progress_sse

    class _Store:
        def fetch_after(self, cursor: int, limit: int = 100):
            assert cursor == 4
            return [
                (
                    5,
                    "scan.progress",
                    {
                        "event_type": "scan.progress",
                        "scan_id": 7,
                        "phase": "primary",
                        "status": "running",
                        "processed_files": 3,
                        "total_files": 10,
                    },
                )
            ]

    class _Request:
        from typing import ClassVar

        headers: ClassVar[dict[str, str]] = {"Last-Event-ID": "4"}

        async def is_disconnected(self) -> bool:
            return True

    async def scenario() -> None:
        bus = AsyncEventBus()
        await bus.start()
        executor = ThreadPoolExecutor(max_workers=1)
        deps = ScanDeps(
            api_executor=executor,
            scan_executor=None,
            scan_orchestrator=SimpleNamespace(
                get_scan_status=lambda: ScanProgress(
                    phase=ScanPhase.PRIMARY,
                    status=ScanStatus.COMPLETED,
                    total_files=10,
                    processed_files=10,
                )
            ),
            search_engine=SimpleNamespace(),
            rd_directory="",
            event_bus=bus,
            scan_error_repository=None,
            scan_metrics_repository=None,
            get_scan_task=lambda: None,
            set_scan_task=lambda _task: None,
            scan_lock=asyncio.Lock(),
            scan_event_store=_Store(),
        )
        try:
            response = await scan_progress_sse(_Request(), deps=deps)
            iterator = response.body_iterator
            snapshot = await anext(iterator)
            replay = await anext(iterator)
            assert "scan.snapshot" in snapshot
            assert replay.startswith("id: 5")
            assert '"event": "scan.progress"' in replay
            await iterator.aclose()
        finally:
            executor.shutdown(wait=True)
            await bus.stop()

    _run(scenario())


def test_sse_replays_last_event_id_from_query() -> None:
    from types import SimpleNamespace

    from dds_core.domain.models import ScanPhase, ScanStatus

    class _Store:
        def fetch_after(self, cursor: int, limit: int = 100):
            assert cursor == 4
            return [
                (
                    5,
                    "scan.progress",
                    {
                        "event_type": "scan.progress",
                        "scan_id": 7,
                        "phase": "primary",
                        "status": "running",
                        "processed_files": 3,
                        "total_files": 10,
                    },
                )
            ]

    class _Request:
        from typing import ClassVar

        headers: ClassVar[dict[str, str]] = {}

        async def is_disconnected(self) -> bool:
            return True

    async def scenario() -> None:
        bus = AsyncEventBus()
        await bus.start()
        executor = ThreadPoolExecutor(max_workers=1)
        deps = ScanDeps(
            api_executor=executor,
            scan_executor=None,
            scan_orchestrator=SimpleNamespace(
                get_scan_status=lambda: ScanProgress(
                    phase=ScanPhase.PRIMARY,
                    status=ScanStatus.COMPLETED,
                )
            ),
            search_engine=SimpleNamespace(),
            rd_directory="",
            event_bus=bus,
            scan_error_repository=None,
            scan_metrics_repository=None,
            get_scan_task=lambda: None,
            set_scan_task=lambda _task: None,
            scan_lock=asyncio.Lock(),
            scan_event_store=_Store(),
        )
        try:
            response = await scan_progress_sse(_Request(), deps=deps, last_event_id="4")
            iterator = response.body_iterator
            await anext(iterator)
            replay = await anext(iterator)
            assert replay.startswith("id: 5")
            await iterator.aclose()
        finally:
            executor.shutdown(wait=True)
            await bus.stop()

    _run(scenario())


def test_sse_without_event_bus_returns_terminal_error() -> None:
    async def scenario() -> None:
        executor = ThreadPoolExecutor(max_workers=1)
        deps = ScanDeps(
            api_executor=executor,
            scan_executor=None,
            scan_orchestrator=SimpleNamespace(
                get_scan_status=lambda: ScanProgress(status=ScanStatus.RUNNING)
            ),
            search_engine=SimpleNamespace(),
            rd_directory="",
            event_bus=None,
            scan_error_repository=None,
            scan_metrics_repository=None,
            get_scan_task=lambda: None,
            set_scan_task=lambda _task: None,
            scan_lock=asyncio.Lock(),
        )

        class Request:
            async def is_disconnected(self) -> bool:
                return False

        response = await scan_progress_sse(Request(), deps=deps)
        iterator = response.body_iterator
        try:
            chunk = await anext(iterator)
            assert '"event":"scan.error"' in chunk
            assert '"status":"error"' in chunk
            with __import__("pytest").raises(StopAsyncIteration):
                await anext(iterator)
        finally:
            await iterator.aclose()
            executor.shutdown(wait=True)

    _run(scenario())
