"""Темы оформления и справочники фильтров."""

from __future__ import annotations

import asyncio
import os
import re
from pathlib import Path

from fastapi import APIRouter

from ..api_errors import ApiError
from ..context import ReferenceDepsDep
from ..schemas.reference import ReferenceMetadataResponse

router = APIRouter()


def _scan_themes_sync() -> list[str]:
    css_dir = Path(__file__).resolve().parent.parent / "static" / "css"
    pattern = re.compile(r"^theme-([a-zA-Z0-9-]+)\.css$")
    themes: list[str] = []
    for entry in os.listdir(css_dir):
        match = pattern.match(entry)
        if match:
            themes.append(match.group(1))
    return sorted(themes)


@router.get("/themes", response_model=list[str])
async def list_themes(*, deps: ReferenceDepsDep) -> list[str]:
    loop = asyncio.get_running_loop()
    try:
        return await loop.run_in_executor(deps.api_executor, _scan_themes_sync)
    except OSError as exc:
        raise ApiError(
            status_code=500,
            detail=f"Не удалось просканировать каталог тем: {exc}",
        ) from exc


@router.get("/filters/metadata", response_model=ReferenceMetadataResponse)
async def get_filter_metadata(*, deps: ReferenceDepsDep) -> ReferenceMetadataResponse:
    if deps.reference_data_service is None:
        raise ApiError(
            status_code=503,
            detail="Сервис справочников не инициализирован.",
        )
    loop = asyncio.get_running_loop()
    try:
        return ReferenceMetadataResponse.model_validate(
            await loop.run_in_executor(
                deps.api_executor,
                deps.reference_data_service.get_references,
            )
        )
    except Exception as exc:
        raise ApiError(
            status_code=500,
            detail=f"Ошибка получения справочников: {exc}",
        ) from exc
