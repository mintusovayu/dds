"""Real ASGI SSE stream under 100 concurrent clients."""

from __future__ import annotations

import asyncio
import socket
import threading
import time
from types import SimpleNamespace

import httpx
import pytest
import uvicorn
from dds_core.application.telemetry import TelemetryRing
from dds_core.domain.events import ScanStarted
from dds_web.auth import require_admin
from dds_web.context import get_system_deps
from dds_web.routers import system
from fastapi import FastAPI


@pytest.mark.asyncio
async def test_100_sse_clients_read_one_event() -> None:
    ring = TelemetryRing(max_events=100)
    for index in range(3):
        ring.append(ScanStarted(scan_id=index))
    app = FastAPI()
    app.include_router(system.router, prefix="/api")
    app.dependency_overrides[get_system_deps] = lambda: SimpleNamespace(telemetry_ring=ring)
    app.dependency_overrides[require_admin] = lambda: SimpleNamespace(user="test")

    async def one(client: httpx.AsyncClient) -> None:
        async with client.stream("GET", "/api/telemetry/stream?lastEventId=0") as response:
            assert response.status_code == 200
            async for line in response.aiter_lines():
                if line.startswith("data: "):
                    return
                if line.startswith("event: gap"):
                    return

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.02)
    limits = httpx.Limits(max_connections=150, max_keepalive_connections=150)
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", limits=limits, trust_env=False) as client:
        await asyncio.wait_for(
            asyncio.gather(*(one(client) for _ in range(100))),
            timeout=20,
        )
    server.should_exit = True
    thread.join(timeout=10)


@pytest.mark.asyncio
async def test_slow_sse_client_does_not_break_stream() -> None:
    ring = TelemetryRing(max_events=50)
    for index in range(60):
        ring.append(ScanStarted(scan_id=index))
    app = FastAPI()
    app.include_router(system.router, prefix="/api")
    app.dependency_overrides[get_system_deps] = lambda: SimpleNamespace(telemetry_ring=ring)
    app.dependency_overrides[require_admin] = lambda: SimpleNamespace(user="test")
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.02)
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", trust_env=False) as client:
        async with client.stream("GET", "/api/telemetry/stream?lastEventId=0") as response:
            assert response.status_code == 200
            await asyncio.sleep(0.8)
            async for line in response.aiter_lines():
                if line.startswith("data: "):
                    break
    server.should_exit = True
    thread.join(timeout=10)
