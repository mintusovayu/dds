"""Фоновый watcher обновляет связи при появлении новых документов."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor

from dds_core.domain import config
from dds_web.bootstrap.background import relation_refresh_loop


class _Service:
    def __init__(self) -> None:
        self.pending = True
        self.refreshed = 0

    def has_pending_documents(self) -> bool:
        return self.pending

    def refresh_incremental(self) -> dict[str, int]:
        self.refreshed += 1
        self.pending = False
        return {"new_documents": 1}


def _run(coro):
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def test_watcher_calls_incremental(monkeypatch) -> None:
    monkeypatch.setattr(config, "RELATION_REFRESH_INTERVAL_SECONDS", 0.01)
    service = _Service()
    executor = ThreadPoolExecutor(max_workers=1)

    async def scenario() -> None:
        task = asyncio.create_task(
            relation_refresh_loop(service, executor)  # type: ignore[arg-type]
        )
        try:
            for _ in range(100):
                if service.refreshed:
                    break
                await asyncio.sleep(0.01)
            assert service.refreshed == 1
            assert not service.pending
        finally:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    try:
        _run(scenario())
    finally:
        executor.shutdown(wait=True)
