"""Database health, backup and restore routes."""

from __future__ import annotations

import asyncio

from dds_core.domain.events import DatabaseRecovered
from dds_core.domain.maintenance import MaintenanceBusyError
from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse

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
    request: Request,
    deps: SystemDepsDep,
    session: AdminSessionDep,
    deep: bool = Query(default=False, description="Полный integrity_check"),
    background: bool = Query(default=False, alias="background"),
) -> DatabaseHealthResponse | JSONResponse:
    """Безопасная диагностика активной и исходной БД."""
    _ = session
    service = deps.database_maintenance_service
    if service is None:
        raise ApiError(status_code=503, detail="Обслуживание БД недоступно.")
    loop = asyncio.get_running_loop()
    active_path = deps.active_db_path or deps.original_db_path
    original_path = deps.original_db_path
    if background:
        registry = getattr(request.app.state, "database_operations", None)
        if registry is None:
            raise ApiError(status_code=503, detail="Трекер операций недоступен.")
        kind = "database-health-deep" if deep else "database-health"
        operation = registry.start(kind, "Проверка БД")
        if operation is None:
            raise ApiError(status_code=409, detail="Проверка БД уже выполняется.")

        def _health_job() -> None:
            try:
                operation.run(lambda _op: service.health(active_path, original_path, deep))
            finally:
                registry.finish(operation)

        loop.run_in_executor(deps.api_executor, _health_job)
        return JSONResponse(
            status_code=202,
            content={"operation_id": operation.id, "status": "queued"},
        )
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


@router.get("/database/operations/{operation_id}")
async def get_database_operation(
    operation_id: str,
    *,
    request: Request,
    session: AdminSessionDep,
) -> dict[str, object]:
    """Progress snapshot for a background DB operation."""
    _ = session
    registry = getattr(request.app.state, "database_operations", None)
    operation = registry.get(operation_id) if registry is not None else None
    if operation is None:
        raise ApiError(status_code=404, detail="Операция не найдена.")
    return operation.snapshot()


@router.get("/database/operations")
async def list_database_operations(
    *,
    request: Request,
    session: AdminSessionDep,
) -> dict[str, object]:
    """Currently running DB operations."""
    _ = session
    registry = getattr(request.app.state, "database_operations", None)
    return {"operations": registry.active() if registry is not None else []}


@router.post("/database/restore", response_model=DatabaseRestoreResponse)
async def restore_database(
    request: DatabaseRestoreRequest,
    *,
    http_request: Request,
    deps: SystemDepsDep,
    session: AdminSessionDep,
    background: bool = Query(default=False, alias="background"),
) -> DatabaseRestoreResponse | JSONResponse:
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
    if background:
        registry = getattr(http_request.app.state, "database_operations", None)
        if registry is None:
            raise ApiError(status_code=503, detail="Трекер операций недоступен.")
        operation = registry.start("database-restore", "Восстановление backup")
        if operation is None:
            raise ApiError(status_code=409, detail="Restore уже выполняется.")
        loop = asyncio.get_running_loop()

        def _restore_job() -> None:
            try:
                operation.run(
                    lambda current: service.restore(
                        deps.original_db_path,
                        request.backup_path,
                        progress=lambda stage, done, total: current.update(
                            stage, done, total, f"{stage}: {done}/{total}"
                        ),
                    )
                )
            finally:
                registry.finish(operation)

        loop.run_in_executor(deps.scan_executor, _restore_job)
        return JSONResponse(
            status_code=202,
            content={"operation_id": operation.id, "status": "queued"},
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
    request: Request,
    deps: SystemDepsDep,
    session: AdminSessionDep,
    background: bool = Query(default=False, alias="background"),
) -> DatabaseBackupResponse | JSONResponse:
    """Создаёт сжатый backup активной БД и проверяет его."""
    _ = session
    service = deps.database_maintenance_service
    if service is None:
        raise ApiError(status_code=503, detail="Обслуживание БД недоступно.")
    original = str(deps.original_db_path)
    active = deps.active_db_path or original
    try:
        config = await asyncio.get_running_loop().run_in_executor(
            deps.api_executor,
            read_config_file,
            deps.config_path,
        )
        keep = int(config.get("dds", {}).get("backup_keep") or 0)
    except Exception:
        keep = 0
    if background:
        registry = getattr(request.app.state, "database_operations", None)
        if registry is None:
            raise ApiError(status_code=503, detail="Трекер операций недоступен.")
        operation = registry.start("database-backup", "Создание backup")
        if operation is None:
            raise ApiError(status_code=409, detail="Backup уже выполняется.")
        loop = asyncio.get_running_loop()

        def _backup_job() -> None:
            try:
                operation.run(
                    lambda current: service.backup(
                        active,
                        original,
                        keep,
                        progress=lambda stage, done, total: current.update(
                            stage, done, total, f"{stage}: {done}/{total}"
                        ),
                    )
                )
            finally:
                registry.finish(operation)

        loop.run_in_executor(deps.scan_executor, _backup_job)
        return JSONResponse(
            status_code=202,
            content={"operation_id": operation.id, "status": "queued"},
        )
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
