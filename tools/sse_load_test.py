"""Нагрузочный тест SSE: N подключений и fan-out событий."""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace

import httpx
import uvicorn
from dds_core.domain.events import ScanProgressUpdated
from dds_core.domain.models import ScanPhase, ScanProgress, ScanStatus
from dds_core.infrastructure.event_bus import AsyncEventBus
from dds_web.context import get_scan_deps
from dds_web.routers import scan
from fastapi import FastAPI


def _app() -> FastAPI:
    bus: AsyncEventBus

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        nonlocal bus
        bus = AsyncEventBus(max_queue_size=1000)
        await bus.start()
        app.state.bus = bus
        app.state.deps = SimpleNamespace(
            event_bus=None,
            sse_event_bus=bus,
            api_executor=None,
            scan_orchestrator=SimpleNamespace(
                get_scan_status=lambda: ScanProgress(
                    phase=ScanPhase.PRIMARY,
                    status=ScanStatus.RUNNING,
                    total_files=100,
                    processed_files=10,
                )
            ),
            get_scan_task=lambda: None,
            scan_queue_enabled=True,
        )
        yield
        await bus.stop()

    app = FastAPI(lifespan=lifespan)
    app.include_router(scan.router, prefix="/api")
    app.dependency_overrides[get_scan_deps] = lambda: app.state.deps
    return app


async def _run(clients: int, events: int) -> dict[str, object]:
    app = _app()
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=8766,
        log_level="warning",
        lifespan="on",
    )
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.05)
    counts: list[int] = [0] * clients
    errors = 0

    async def client_task(index: int, ready: asyncio.Event) -> None:
        nonlocal errors
        try:
            async with (
                httpx.AsyncClient(timeout=None, trust_env=False) as c,
                c.stream("GET", "http://127.0.0.1:8766/api/scan/progress") as r,
            ):
                if r.status_code != 200:
                    errors += 1
                    ready.set()
                    return
                async for line in r.aiter_lines():
                    if line.startswith("data:"):
                        counts[index] += 1
                        if counts[index] >= 1:
                            ready.set()
                        if counts[index] >= events + 1:
                            return
        except Exception:
            errors += 1
            ready.set()

    readies = [asyncio.Event() for _ in range(clients)]
    tasks = [asyncio.create_task(client_task(i, readies[i])) for i in range(clients)]
    started = time.perf_counter()
    await asyncio.wait_for(asyncio.gather(*(e.wait() for e in readies)), timeout=30)
    connect_s = time.perf_counter() - started
    await asyncio.sleep(0.3)
    for _ in range(events):
        app.state.bus.publish(
            ScanProgressUpdated(
                scan_id=1,
                processed_files=11,
                total_files=100,
            )
        )
        await asyncio.sleep(0.03)
    await asyncio.sleep(1.0)
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    server.should_exit = True
    await task
    return {
        "clients": clients,
        "events": events,
        "connect_seconds": round(connect_s, 3),
        "errors": errors,
        "min_events_per_client": min(counts),
        "max_events_per_client": max(counts),
        "avg_events_per_client": round(sum(counts) / clients, 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--clients", type=int, default=500)
    parser.add_argument("--events", type=int, default=20)
    args = parser.parse_args()
    print(json.dumps(asyncio.run(_run(args.clients, args.events)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
