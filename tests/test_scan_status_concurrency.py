"""Конкурентный /api/scan/status не блокирует event loop."""

from __future__ import annotations

import asyncio
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from dds_core.domain.models import ScanPhase, ScanProgress, ScanStatus
from dds_web.routers.scan import get_scan_status


class _SlowOrchestrator:
    def get_scan_status(self) -> ScanProgress:
        time.sleep(0.15)
        return ScanProgress(
            phase=ScanPhase.PRIMARY,
            status=ScanStatus.COMPLETED,
            total_files=1,
            processed_files=1,
        )

    def secondary_recovery_required(self) -> bool:
        time.sleep(0.15)
        return False


@pytest.mark.asyncio
async def test_status_requests_do_not_block_heartbeat() -> None:
    executor = ThreadPoolExecutor(max_workers=4)
    deps = SimpleNamespace(
        api_executor=executor,
        scan_orchestrator=_SlowOrchestrator(),
    )
    ticks = 0
    stop = False

    async def heartbeat() -> None:
        nonlocal ticks
        while not stop:
            await asyncio.sleep(0.01)
            ticks += 1

    hb = asyncio.create_task(heartbeat())
    try:
        responses = await asyncio.gather(*[get_scan_status(deps=deps) for _ in range(10)])
    finally:
        stop = True
        await hb
        executor.shutdown(wait=True)

    assert len(responses) == 10
    assert all(item.status == "completed" for item in responses)
    assert ticks >= 10
