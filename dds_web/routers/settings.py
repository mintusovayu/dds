"""Settings read/update routes."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

from fastapi import APIRouter, HTTPException

from ..auth import AdminSessionDep
from ..bootstrap.config_contract import resolve_path_value
from ..config_io import read_config_file, write_config_file
from ..context import SystemDepsDep
from ..schemas.system import (
    SettingsResponse,
    SettingsUpdateRequest,
    SettingsUpdateResponse,
)

router = APIRouter()


@router.get("/settings", response_model=SettingsResponse)
async def get_settings(
    *,
    deps: SystemDepsDep,
    session: AdminSessionDep,
) -> SettingsResponse:
    _ = session
    loop = asyncio.get_running_loop()
    config = await loop.run_in_executor(
        deps.api_executor,
        read_config_file,
        deps.config_path,
    )
    dds_config = config.get("dds", {})
    configured_registry = dds_config.get("tqr_registry_path", "")
    return SettingsResponse(
        rd_directory=dds_config.get("rd_directory", deps.rd_directory),
        db_path=dds_config.get("db_path", "dds_database.db"),
        modules_directory=dds_config.get("modules_directory", "dds_modules"),
        tqr_registry_path=deps.tqr_registry_path or configured_registry,
        log_directory=dds_config.get("log_directory", "dds_logs"),
    )


@router.post("/settings", response_model=SettingsUpdateResponse)
async def update_settings(
    request: SettingsUpdateRequest,
    *,
    deps: SystemDepsDep,
    session: AdminSessionDep,
) -> SettingsUpdateResponse:
    _ = session
    loop = asyncio.get_running_loop()
    current_status = await loop.run_in_executor(
        deps.api_executor,
        deps.scan_orchestrator.get_scan_status,
    )
    if current_status.status.value == "running":
        raise HTTPException(
            status_code=409,
            detail="Изменение настроек недоступно во время сканирования.",
        )
    config = await loop.run_in_executor(
        deps.api_executor,
        read_config_file,
        deps.config_path,
    )
    if not config:
        raise HTTPException(status_code=500, detail="Файл конфигурации повреждён.")
    dds_config = config.setdefault("dds", {})
    requires_restart = False

    if request.rd_directory is not None:
        rd_path = resolve_path_value(request.rd_directory, deps.config_path)
        is_dir = await loop.run_in_executor(deps.api_executor, os.path.isdir, rd_path)
        if not is_dir:
            raise HTTPException(
                status_code=400,
                detail=f"Каталог не существует: {request.rd_directory}",
            )
        dds_config["rd_directory"] = request.rd_directory
        # Path-dependent services (native/relations/export) are built at
        # startup; changing only the context path would leave them stale.
        requires_restart = True

    if request.db_path is not None:
        db_value = request.db_path.strip()
        if not db_value:
            raise HTTPException(status_code=400, detail="Путь к БД не может быть пустым.")
        db_path = Path(resolve_path_value(db_value, deps.config_path))
        if db_path != Path(":memory:"):
            try:
                db_path.parent.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                raise HTTPException(
                    status_code=400,
                    detail=f"Каталог БД недоступен: {exc}",
                ) from exc
            if not await loop.run_in_executor(
                deps.api_executor, os.access, str(db_path.parent), os.W_OK
            ):
                raise HTTPException(
                    status_code=400,
                    detail=f"Каталог БД недоступен для записи: {db_path.parent}",
                )
        dds_config["db_path"] = db_value
        requires_restart = True

    if request.log_directory is not None:
        log_directory = request.log_directory.strip() or "dds_logs"
        log_path = Path(resolve_path_value(log_directory, deps.config_path))
        try:
            log_path.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Не удалось создать каталог логов: {exc}",
            ) from exc
        if not await loop.run_in_executor(deps.api_executor, os.access, str(log_path), os.W_OK):
            raise HTTPException(
                status_code=400,
                detail=f"Каталог логов недоступен для записи: {log_path}",
            )
        dds_config["log_directory"] = log_directory
        requires_restart = True

    if request.tqr_registry_path is not None:
        registry_path = request.tqr_registry_path.strip()
        if registry_path:
            registry_abs = resolve_path_value(registry_path, deps.config_path)
            exists = await loop.run_in_executor(deps.api_executor, os.path.isfile, registry_abs)
            if not exists or not registry_path.lower().endswith(".xlsx"):
                raise HTTPException(
                    status_code=400,
                    detail="Реестр TQR должен быть существующим .xlsx-файлом.",
                )
        dds_config["tqr_registry_path"] = registry_path
        requires_restart = True

    try:
        await loop.run_in_executor(
            deps.api_executor,
            write_config_file,
            deps.config_path,
            config,
        )
    except OSError as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Ошибка записи конфигурации: {exc}",
        ) from exc

    message = "Настройки обновлены."
    if requires_restart:
        message += " Требуется перезапуск DDS для применения изменений."
    return SettingsUpdateResponse(
        message=message,
        requires_restart=requires_restart,
        settings=SettingsResponse(
            rd_directory=dds_config.get("rd_directory", ""),
            db_path=dds_config.get("db_path", ""),
            modules_directory=dds_config.get("modules_directory", ""),
            tqr_registry_path=dds_config.get("tqr_registry_path", ""),
            log_directory=dds_config.get("log_directory", "dds_logs"),
        ),
    )
