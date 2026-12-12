"""Системные настройки, экспорт имён и диагностика."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from pathlib import Path

from dds_core.application.memory_guard import MemoryBudget, rss_mb
from dds_core.domain import config as core_config
from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse

from ..api_errors import ApiError
from ..auth import AdminSessionDep
from ..bootstrap.config_contract import resolve_path_value
from ..bootstrap.startup_telemetry import read_startup_events
from ..config_io import read_config_file
from ..context import SystemDepsDep
from ..observability import collect_metrics, parse_thresholds
from ..process_metrics import collect_process_metrics
from ..render_telemetry import read_render_events
from ..runtime_snapshot import build_runtime_snapshot
from ..schemas.system import (
    DiagnosticsResponse,
    HealthResponse,
    ReadyResponse,
    RuntimeSnapshotResponse,
    SystemAlertsResponse,
    SystemConnectionResponse,
    SystemMetricsResponse,
    TelemetryEventsResponse,
)
from ..supervisor_client import fetch_supervisor_telemetry

router = APIRouter()


@router.get("/healthz", response_model=HealthResponse)
async def healthz() -> HealthResponse:
    """Лёгкий liveness-check для supervisor/probe."""
    return HealthResponse(status="ok", version=core_config.APP_VERSION)


@router.get("/readyz", response_model=ReadyResponse)
async def readyz(*, deps: SystemDepsDep) -> ReadyResponse:
    """Readiness: БД доступна и не находится в ошибке."""
    service = deps.database_maintenance_service
    active = deps.active_db_path or deps.original_db_path
    original = deps.original_db_path
    if service is None:
        if not Path(active).is_file():
            raise ApiError(status_code=503, detail="БД недоступна.")
        return ReadyResponse(status="ready")
    loop = asyncio.get_running_loop()
    health = await loop.run_in_executor(
        deps.api_executor,
        service.health,
        active,
        original,
        False,
    )
    active_health = health.get("active", health)
    if active_health.get("error") or not active_health.get("exists"):
        error = active_health.get("error") or "файл не найден"
        raise ApiError(status_code=503, detail=f"БД не готова: {error}")
    # Public readiness must not disclose deployment layout or corpus size.
    # Path/schema/count remain available via the admin database health route.
    return ReadyResponse(status="ready")


@router.get("/system/connection", response_model=SystemConnectionResponse)
async def system_connection(request: Request) -> SystemConnectionResponse:
    """Серверная статистика задержки HTTP для индикатора соединения."""
    stats = getattr(request.app.state, "request_stats", None)
    payload: dict[str, object] = {
        "server_time": time.time(),
        "api": stats.snapshot()
        if stats is not None
        else {
            "samples": 0,
            "errors": 0,
            "error_rate": 0.0,
            "avg_ms": None,
            "p50_ms": None,
            "p95_ms": None,
            "p99_ms": None,
            "max_ms": None,
            "paths": {},
        },
    }
    return SystemConnectionResponse.model_validate(payload)


@router.get("/system/metrics", response_model=SystemMetricsResponse)
async def system_metrics(
    *,
    request: Request,
    deps: SystemDepsDep,
    session: AdminSessionDep,
) -> dict[str, object]:
    """JSON-метрики для внешнего мониторинга."""
    _ = session
    loop = asyncio.get_running_loop()
    config = await loop.run_in_executor(
        deps.api_executor,
        read_config_file,
        deps.config_path,
    )
    try:
        thresholds = parse_thresholds(config)
    except ValueError:
        thresholds = parse_thresholds({})
    log_dir_value = str(config.get("dds", {}).get("log_directory") or "dds_logs")
    log_directory = resolve_path_value(log_dir_value, deps.config_path)
    service = deps.database_maintenance_service
    active = deps.active_db_path or deps.original_db_path
    original = deps.original_db_path
    db_health = None
    candidates: list[dict] = []
    if service is not None:
        db_health_raw = await loop.run_in_executor(
            deps.api_executor, service.health, active, original, False
        )
        db_health = db_health_raw.get("active", db_health_raw)
        candidates = await loop.run_in_executor(deps.api_executor, service.candidates, original)
    scan_status = await loop.run_in_executor(
        deps.api_executor, deps.scan_orchestrator.get_scan_status
    )
    error_stats = None
    if deps.scan_error_repository is not None:
        error_stats = await loop.run_in_executor(
            deps.api_executor, deps.scan_error_repository.get_stats
        )
    event_bus_stats = None
    event_bus_stats = deps.event_bus.get_queue_stats() if deps.event_bus is not None else None
    sse_bus_stats = deps.sse_event_bus.get_queue_stats() if deps.sse_event_bus is not None else None
    pool_stats = None
    try:
        pool_stats = deps.db_pool_stats()
    except Exception:
        pool_stats = {}
    tag_index_stats = None
    if deps.tag_lookup_service is not None:
        try:
            tag_index_stats = deps.tag_lookup_service.stats()
        except Exception:
            tag_index_stats = {}
    lease_age_seconds = None
    lease = getattr(request.app.state, "leader_lease", None)
    lease_path = getattr(lease, "_path", None)
    if lease_path is not None:
        try:
            lease_age_seconds = max(0.0, time.time() - Path(lease_path).stat().st_mtime)
        except OSError:
            lease_age_seconds = None
    request_stats = getattr(request.app.state, "request_stats", None)
    paths = request_stats.snapshot().get("paths", {}) if request_stats is not None else {}
    query_latency = {
        "search": paths.get("GET /api/search", {}),
        "tags": paths.get("GET /api/tags/search", {}),
    }
    return collect_metrics(
        active_db_path=active,
        original_db_path=original,
        config_path=deps.config_path,
        log_directory=log_directory,
        scan_status=scan_status,
        database_health=db_health,
        backup_candidates=candidates,
        scan_error_stats=error_stats,
        thresholds=thresholds,
        event_bus_stats=event_bus_stats,
        sse_event_bus_stats=sse_bus_stats,
        pool_stats=pool_stats,
        query_latency=query_latency,
        tag_index_stats=tag_index_stats,
        lease_age_seconds=lease_age_seconds,
        process_metrics=collect_process_metrics(),
    )


@router.get("/system/alerts", response_model=SystemAlertsResponse)
async def system_alerts(
    *,
    request: Request,
    deps: SystemDepsDep,
    session: AdminSessionDep,
) -> SystemAlertsResponse:
    """Только алерты, вычисленные по тем же метрикам."""
    metrics = await system_metrics(request=request, deps=deps, session=session)
    alerts = metrics.get("alerts")
    return SystemAlertsResponse(alerts=alerts if isinstance(alerts, list) else [])


@router.get("/runtime/snapshot", response_model=RuntimeSnapshotResponse)
async def runtime_snapshot(
    *,
    request: Request,
    deps: SystemDepsDep,
    session: AdminSessionDep,
) -> dict[str, object]:
    """One runtime envelope for dashboards and telemetry clients."""
    metrics = await system_metrics(request=request, deps=deps, session=session)
    diagnostics = await get_diagnostics(deps=deps, session=session)
    ring = deps.telemetry_ring
    telemetry = ring.stats() if ring is not None else {}
    supervisor = await asyncio.to_thread(fetch_supervisor_telemetry)
    snapshot = build_runtime_snapshot(metrics=metrics, diagnostics=diagnostics, telemetry=telemetry)
    snapshot["supervisor"] = supervisor
    snapshot["render_worker"] = await asyncio.to_thread(read_render_events)
    snapshot["startup"] = await asyncio.to_thread(read_startup_events)
    return snapshot


@router.get("/telemetry/stream")
async def telemetry_stream(
    *,
    request: Request,
    deps: SystemDepsDep,
    _session: AdminSessionDep,
    last_event_id: int = Query(0, alias="lastEventId", ge=0),
) -> StreamingResponse:
    """SSE stream of telemetry envelopes with gap markers."""
    ring = deps.telemetry_ring
    if ring is None:
        raise ApiError(status_code=503, detail="Telemetry недоступна.")

    async def _events() -> AsyncIterator[str]:
        header = request.headers.get("Last-Event-ID", "")
        last = max(last_event_id, int(header)) if header.isdigit() else last_event_id
        idle = 0.0
        shutdown_event = request.app.state.__dict__.get("shutdown_event")
        while True:
            if (
                shutdown_event is not None and shutdown_event.is_set()
            ) or await request.is_disconnected():
                return
            events, gap = ring.events_after(last)
            if gap:
                yield "event: gap\ndata: {}\n\n"
            if events:
                for event in events:
                    last = int(event["event_id"])
                    yield f"id: {last}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"
                idle = 0.0
            else:
                await asyncio.sleep(0.5)
                idle += 0.5
                if idle >= 15:
                    yield ": heartbeat\n\n"
                    idle = 0.0

    return StreamingResponse(
        _events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/telemetry/events", response_model=TelemetryEventsResponse)
async def telemetry_events(
    *,
    deps: SystemDepsDep,
    session: AdminSessionDep,
    limit: int = 200,
) -> TelemetryEventsResponse:
    """Recent telemetry envelopes and bounded-ring statistics."""
    _ = session
    ring = deps.telemetry_ring
    if ring is None:
        return TelemetryEventsResponse(events=[], stats={})
    return TelemetryEventsResponse(events=ring.snapshot(limit), stats=ring.stats())


@router.get("/diagnostics", response_model=DiagnosticsResponse)
async def get_diagnostics(
    *,
    deps: SystemDepsDep,
    session: AdminSessionDep,
) -> dict:
    """Диагностическая информация для администраторов."""
    _ = session
    result: dict = {}
    if deps.event_bus is not None:
        result["event_bus"] = deps.event_bus.get_queue_stats()
    result["search_capabilities"] = sorted(deps.search_engine.get_backend_capabilities())
    result["db_pool"] = deps.db_pool_stats()
    if deps.word_index_cache is not None:
        result["word_index_cache"] = deps.word_index_cache.get_stats()
    if deps.render_cache is not None:
        result["render_cache"] = deps.render_cache.stats()
    if deps.enrichment_cache is not None:
        result["search_enrichment_cache"] = deps.enrichment_cache.stats()
    if deps.cache_budget is not None:
        result["cache_budget"] = deps.cache_budget.stats()
    result["process"] = {"rss_mb": rss_mb(), "memory_limit_mb": MemoryBudget().limit_mb}
    return result
