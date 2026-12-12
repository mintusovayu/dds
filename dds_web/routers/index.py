"""Состояние индексации."""

from __future__ import annotations

import asyncio

from dds_core.application.timeout_guard import run_with_timeout
from fastapi import APIRouter, HTTPException, Query

from ..api_errors import ApiError
from ..context import IndexDepsDep, require_event_bus
from ..scan_admin import scan_admin
from ..schemas.index import IndexStatusResponse

router = APIRouter()


@router.get("/index/status", response_model=IndexStatusResponse)
async def get_index_status(
    refresh: bool = Query(
        default=False,
        description="Принудительный пересчёт состояния индексации.",
    ),
    *,
    deps: IndexDepsDep,
) -> IndexStatusResponse:
    event_bus = require_event_bus(deps)
    try:
        loop = asyncio.get_running_loop()
        if refresh:
            current_status = await loop.run_in_executor(
                deps.api_executor,
                deps.scan_orchestrator.get_scan_status,
            )
            if current_status.status.value == "running":
                raise ApiError(
                    status_code=409,
                    detail="Пересчёт состояния недоступен во время сканирования.",
                )
            try:
                index_status = await run_with_timeout(
                    loop.run_in_executor(
                        deps.scan_executor,
                        scan_admin(deps.scan_orchestrator).refresh_index_status,
                        deps.rd_directory,
                    ),
                    operation="index.refresh",
                    event_bus=event_bus,
                    context=deps.rd_directory,
                    recovery_action="Пересчёт прерван по таймауту.",
                )
            except TimeoutError:
                raise ApiError(
                    status_code=504,
                    detail="Пересчёт не завершился. Попробуйте позже.",
                ) from None
        else:
            index_status = scan_admin(deps.scan_orchestrator).get_cached_index_status(
                deps.rd_directory
            )
    except HTTPException:
        raise
    except Exception as exc:
        raise ApiError(
            status_code=500,
            detail=f"Не удалось получить состояние индексации: {exc}",
        ) from exc
    return IndexStatusResponse(
        state=index_status.state.value,
        refreshing=bool(
            getattr(scan_admin(deps.scan_orchestrator), "is_index_refreshing", lambda: False)()
        ),
        total_files_in_directory=index_status.total_files_in_directory,
        indexed_files=index_status.indexed_files,
        duplicate_files_on_disk=index_status.duplicate_files_on_disk,
        new_files=index_status.new_files,
        modified_files=index_status.modified_files,
        unindexed_files=index_status.unindexed_files,
        excluded_files=index_status.excluded_files,
        search_available=index_status.search_available,
        message=index_status.message,
        progress_percent=index_status.progress_percent,
        is_fully_indexed=index_status.is_fully_indexed,
    )
