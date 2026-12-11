"""Маршруты реестра модулей."""

from __future__ import annotations

import asyncio

from dds_core.domain.models import ModuleStatus
from fastapi import APIRouter

from ..api_errors import ApiError
from ..context import ModuleDepsDep
from ..schemas.modules import ModuleInfoResponse, ModuleListResponse

router = APIRouter()


@router.get("/modules", response_model=ModuleListResponse)
async def list_modules(*, deps: ModuleDepsDep) -> ModuleListResponse:
    loop = asyncio.get_running_loop()
    infos = await loop.run_in_executor(
        deps.api_executor,
        deps.module_lifecycle.get_all_module_info,
    )
    modules = [
        ModuleInfoResponse(
            module_name=info.module_name,
            version=info.version,
            api_version=info.api_version,
            status=info.status.value,
            description=info.description,
            scan_phase=info.scan_phase.value,
        )
        for info in infos.values()
    ]
    return ModuleListResponse(modules=modules)


@router.get("/modules/{module_name}", response_model=ModuleInfoResponse)
async def get_module_status(
    module_name: str,
    *,
    deps: ModuleDepsDep,
) -> ModuleInfoResponse:
    loop = asyncio.get_running_loop()
    infos = await loop.run_in_executor(
        deps.api_executor,
        deps.module_lifecycle.get_all_module_info,
    )
    info = infos.get(module_name)
    if info is None or info.status == ModuleStatus.REMOVED:
        raise ApiError(status_code=404, detail=f"Модуль не найден: {module_name}")
    return ModuleInfoResponse(
        module_name=info.module_name,
        version=info.version,
        api_version=info.api_version,
        status=info.status.value,
        description=info.description,
        scan_phase=info.scan_phase.value,
    )
