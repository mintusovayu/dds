"""REST API DDS: сборка роутеров."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from .auth import require_api_session
from .context import APIContext, CtxDep, get_context
from .routers.auth import router as auth_router
from .routers.database import router as database_router
from .routers.documents import router as documents_router
from .routers.dwg import router as dwg_router
from .routers.imports import router as imports_router
from .routers.index import router as index_router
from .routers.logs import router as logs_router
from .routers.modules import router as modules_router
from .routers.office_renderer import router as office_renderer_router
from .routers.reference import router as reference_router
from .routers.scan import router as scan_router
from .routers.search import router as search_router
from .routers.settings import router as settings_router
from .routers.system import router as system_router
from .routers.tags import router as tags_router
from .schemas.system import (
    FileNamesExportInfoResponse,
    FileNamesExportResponse,
    SettingsResponse,
    SettingsUpdateRequest,
    SettingsUpdateResponse,
)

__all__ = [
    "APIContext",
    "CtxDep",
    "FileNamesExportInfoResponse",
    "FileNamesExportResponse",
    "SettingsResponse",
    "SettingsUpdateRequest",
    "SettingsUpdateResponse",
    "get_context",
]

router = APIRouter(
    prefix="/api",
    tags=["DDS API"],
    dependencies=[Depends(require_api_session)],
)
router.include_router(system_router)
router.include_router(modules_router)
router.include_router(office_renderer_router)
router.include_router(search_router)
router.include_router(tags_router)
router.include_router(reference_router)
router.include_router(auth_router)
router.include_router(documents_router)
router.include_router(dwg_router)
router.include_router(database_router)
router.include_router(settings_router)
router.include_router(logs_router)
router.include_router(imports_router)
router.include_router(index_router)
router.include_router(scan_router)
