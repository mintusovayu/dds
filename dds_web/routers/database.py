"""Database health, backup and restore routes."""

from __future__ import annotations

import asyncio

from dds_core.domain.events import DatabaseRecovered
from dds_core.domain.maintenance import MaintenanceBusyError
from fastapi import APIRouter, Query

from ..api_errors import ApiError
from ..auth import AdminSessionDep
from ..config_io import read_config_file
from ..context import SystemDepsDep
from ..schemas.system import (
    DatabaseBackupResponse,
    DatabaseHealthResponse,
    DatabaseRestoreCandidatesResponse,
    DatabaseRestoreRequest,
    DatabaseRestoreResponse,
)

router = APIRouter()


@router.get("/database/health", response_model=DatabaseHealthResponse)
async def get_database_health(
    *,
    deps: SystemDepsDep,
    session: AdminSessionDep,
    deep: bool = Query(default=False, description="Полный integrity_check"),
) -> DatabaseHealthResponse:
    """Безопасная диагностика активной и исходной БД."""
    _ = session
    service = deps.database_maintenance_service
    if service is None:
        raise ApiError(status_code=503, detail="Обслуживание БД недоступно.")
    loop = asyncio.get_running_loop()
    active_path = deps.active_db_path or deps.original_db_path
    original_path = deps.original_db_path
    health = await loop.run_in_executor(
        deps.api_executor, service.health, active_path, original_path, deep
    )
    return DatabaseHealthResponse.model_validate(
        {
            "mode": deps.database_mode,
            "degraded_reason": deps.degraded_reason,
            "recovery_source": deps.recovery_source,
            **health,
        }
    )


@router.get("/database/restore/candidates", response_model=DatabaseRestoreCandidatesResponse)
async def get_database_restore_candidates(
    *,
    deps: SystemDepsDep,
    session: AdminSessionDep,
) -> DatabaseRestoreCandidatesResponse:
    """Список валидных backup для восстановления."""
    _ = session
    service = deps.database_maintenance_service
    if service is None:
        raise ApiError(status_code=503, detail="Обслуживание БД недоступно.")
    loop = asyncio.get_running_loop()
    candidates = await loop.run_in_executor(
        deps.api_executor,
        service.candidates,
        deps.original_db_path,
    )
    return DatabaseRestoreCandidatesResponse(candidates=candidates)


@router.post("/database/restore", response_model=DatabaseRestoreResponse)
async def restore_database(
    request: DatabaseRestoreRequest,
    *,
    deps: SystemDepsDep,
    session: AdminSessionDep,
) -> DatabaseRestoreResponse:
    """Восстанавливает original из backup и сохраняет повреждённый файл."""
    _ = session
    if deps.database_mode != "recovery":
        raise ApiError(
            status_code=409,
            detail="Восстановление доступно только в recovery-режиме.",
        )
    if not request.confirm:
        raise ApiError(
            status_code=400,
            detail="Требуется confirm=true.",
        )
    service = deps.database_maintenance_service
    if service is None:
        raise ApiError(status_code=503, detail="Обслуживание БД недоступно.")
    candidates = await asyncio.get_running_loop().run_in_executor(
        deps.api_executor,
        service.candidates,
        deps.original_db_path,
    )
    allowed = {item["path"] for item in candidates}
    if request.backup_path not in allowed:
        raise ApiError(
            status_code=400,
            detail="Backup не входит в список валидных кандидатов.",
        )
    try:
        result = await asyncio.get_running_loop().run_in_executor(
            deps.scan_executor,
            service.restore,
            deps.original_db_path,
            request.backup_path,
        )
    except MaintenanceBusyError as exc:
        raise ApiError(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        raise ApiError(
            status_code=500,
            detail=f"Ошибка восстановления: {exc}",
        ) from exc
    result["restart_required"] = True
    result["message"] = "БД восстановлена. Перезапустите DDS, чтобы использовать её."
    event_bus = deps.event_bus
    if event_bus is not None:
        event_bus.publish(
            DatabaseRecovered(
                original_path=deps.original_db_path,
                backup_path=request.backup_path,
            )
        )
    return DatabaseRestoreResponse.model_validate(result)


@router.post("/database/backup", response_model=DatabaseBackupResponse)
async def create_database_backup(
    *,
    deps: SystemDepsDep,
    session: AdminSessionDep,
) -> DatabaseBackupResponse:
    """Создаёт сжатый backup активной БД и проверяет его."""
    _ = session
    service = deps.database_maintenance_service
    if service is None:
        raise ApiError(status_code=503, detail="Обслуживание БД недоступно.")
    original = str(deps.original_db_path)
    active = deps.active_db_path or original
    try:
        loop = asyncio.get_running_loop()
        config = await loop.run_in_executor(
            deps.api_executor,
            read_config_file,
            deps.config_path,
        )
        keep = int(config.get("dds", {}).get("backup_keep") or 0)
    except Exception:
        keep = 0
    try:
        result = await asyncio.get_running_loop().run_in_executor(
            deps.scan_executor,
            service.backup,
            active,
            original,
            keep,
        )
    except MaintenanceBusyError as exc:
        raise ApiError(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        raise ApiError(
            status_code=500,
            detail=f"Ошибка создания backup: {exc}",
        ) from exc
    return DatabaseBackupResponse.model_validate(result)
