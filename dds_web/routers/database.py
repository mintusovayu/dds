"""Database health, backup and restore routes."""

from __future__ import annotations

import asyncio

from dds_core.domain.events import DatabaseRecovered
from fastapi import APIRouter, HTTPException, Query

from ..auth import AdminSessionDep
from ..context import SystemDepsDep
from ..schemas.system import DatabaseRestoreRequest

router = APIRouter()


@router.get("/database/health")
async def get_database_health(
    *,
    deps: SystemDepsDep,
    session: AdminSessionDep,
    deep: bool = Query(default=False, description="Полный integrity_check"),
) -> dict:
    """Безопасная диагностика активной и исходной БД."""
    _ = session
    service = getattr(deps, "database_maintenance_service", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Обслуживание БД недоступно.")
    loop = asyncio.get_running_loop()
    active_path = getattr(deps, "active_db_path", "") or getattr(deps, "original_db_path", "")
    original_path = getattr(deps, "original_db_path", "")
    health = await loop.run_in_executor(
        deps.api_executor, service.health, active_path, original_path, deep
    )
    return {
        "mode": getattr(deps, "database_mode", "normal"),
        "degraded_reason": getattr(deps, "degraded_reason", ""),
        "recovery_source": getattr(deps, "recovery_source", ""),
        **health,
    }


@router.get("/database/restore/candidates")
async def get_database_restore_candidates(
    *,
    deps: SystemDepsDep,
    session: AdminSessionDep,
) -> dict:
    """Список валидных backup для восстановления."""
    _ = session
    service = getattr(deps, "database_maintenance_service", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Обслуживание БД недоступно.")
    loop = asyncio.get_running_loop()
    candidates = await loop.run_in_executor(
        deps.api_executor,
        service.candidates,
        getattr(deps, "original_db_path", ""),
    )
    return {"candidates": candidates}


@router.post("/database/restore")
async def restore_database(
    request: DatabaseRestoreRequest,
    *,
    deps: SystemDepsDep,
    session: AdminSessionDep,
) -> dict:
    """Восстанавливает original из backup и сохраняет повреждённый файл."""
    _ = session
    if getattr(deps, "database_mode", "normal") != "recovery":
        raise HTTPException(
            status_code=409,
            detail="Восстановление доступно только в recovery-режиме.",
        )
    if not request.confirm:
        raise HTTPException(
            status_code=400,
            detail="Требуется confirm=true.",
        )
    service = getattr(deps, "database_maintenance_service", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Обслуживание БД недоступно.")
    candidates = await asyncio.get_running_loop().run_in_executor(
        deps.api_executor,
        service.candidates,
        getattr(deps, "original_db_path", ""),
    )
    allowed = {item["path"] for item in candidates}
    if request.backup_path not in allowed:
        raise HTTPException(
            status_code=400,
            detail="Backup не входит в список валидных кандидатов.",
        )
    try:
        result = await asyncio.get_running_loop().run_in_executor(
            deps.scan_executor,
            service.restore,
            getattr(deps, "original_db_path", ""),
            request.backup_path,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Ошибка восстановления: {exc}",
        ) from exc
    result["restart_required"] = True
    result["message"] = "БД восстановлена. Перезапустите DDS, чтобы использовать её."
    event_bus = getattr(deps, "event_bus", None)
    if event_bus is not None:
        event_bus.publish(
            DatabaseRecovered(
                original_path=getattr(deps, "original_db_path", ""),
                backup_path=request.backup_path,
            )
        )
    return result


@router.post("/database/backup")
async def create_database_backup(
    *,
    deps: SystemDepsDep,
    session: AdminSessionDep,
) -> dict:
    """Создаёт сжатый backup активной БД и проверяет его."""
    _ = session
    service = getattr(deps, "database_maintenance_service", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Обслуживание БД недоступно.")
    original = str(getattr(deps, "original_db_path", "dds_database.db"))
    active = getattr(deps, "active_db_path", "") or original
    try:
        result = await asyncio.get_running_loop().run_in_executor(
            deps.scan_executor,
            service.backup,
            active,
            original,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Ошибка создания backup: {exc}",
        ) from exc
    return result
