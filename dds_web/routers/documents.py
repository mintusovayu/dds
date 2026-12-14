"""Маршруты документов, предпросмотра и подсветки."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Iterator
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse, StreamingResponse
from starlette.background import BackgroundTask

from ..api_errors import ApiError
from ..context import DocumentDepsDep
from .document_archive_preview import (
    native_archive_entry_preview,
)
from .document_archive_preview import (
    router as document_archive_preview_router,
)
from .document_card import (
    get_document,
    get_document_card,
)
from .document_card import (
    router as document_card_router,
)
from .document_pages import (
    delete_document,
    get_page_highlights,
    get_page_text,
    get_pages_text_batch,
    render_document_page,
    thumbnail_document_page,
)
from .document_pages import (
    router as document_pages_router,
)
from .document_preview import (
    document_editable_archive_tree,
    native_document_files,
    native_document_preview,
)
from .document_preview import (
    router as document_preview_router,
)

__all__ = [
    "delete_document",
    "document_editable_archive_tree",
    "get_document",
    "get_document_card",
    "get_page_highlights",
    "get_page_text",
    "get_pages_text_batch",
    "native_archive_entry_preview",
    "native_document_files",
    "native_document_preview",
    "render_document_page",
    "thumbnail_document_page",
]

router = APIRouter()


_SET_KEY_RE = re.compile(r"^[A-Za-z0-9]+(?:-[A-Za-z0-9]+){2}$")


def _stream_download(
    path: Path,
    filename: str,
    media_type: str,
) -> StreamingResponse:
    """Отдаёт файл целиком, намеренно игнорируя Range.

    Persepolis/некоторые download-менеджеры сначала запрашивают
    ``Range: bytes=0-30`` для определения типа файла. Если ответить
    ``206``, PDF-менеджер может сохранить только эти 31 байт.
    Для PDF поэтому отключаем Range и отдаём полный поток.
    """

    def iterator() -> Iterator[bytes]:
        with path.open("rb") as source:
            while True:
                chunk = source.read(1024 * 1024)
                if not chunk:
                    break
                yield chunk

    headers = {
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Content-Length": str(path.stat().st_size),
        "Accept-Ranges": "none",
    }
    return StreamingResponse(
        iterator(),
        media_type=media_type,
        headers=headers,
        background=BackgroundTask(lambda: path.unlink(missing_ok=True)),
    )


@router.get("/documents/sets/{set_key}/archive")
async def download_document_set_archive(
    set_key: str,
    *,
    deps: DocumentDepsDep,
) -> FileResponse:
    """Скачать ZIP с последними ревизиями документов комплекта."""
    if not _SET_KEY_RE.fullmatch(set_key):
        raise ApiError(status_code=400, detail="Некорректный код комплекта.")
    service = deps.document_set_export_service
    if service is None:
        raise ApiError(status_code=503, detail="Экспорт комплекта недоступен.")
    loop = asyncio.get_running_loop()
    try:
        path, filename = await loop.run_in_executor(
            deps.preview_executor or deps.api_executor,
            service.build_zip,
            set_key,
        )
    except FileNotFoundError as exc:
        raise ApiError(status_code=404, detail=str(exc)) from exc
    return FileResponse(
        path,
        media_type="application/zip",
        filename=filename,
        background=BackgroundTask(lambda: path.unlink(missing_ok=True)),
    )


@router.get("/documents/sets/{set_key}/merged")
@router.get("/documents/sets/{set_key}/merged.pdf", include_in_schema=False)
async def download_document_set_pdf(
    set_key: str,
    *,
    deps: DocumentDepsDep,
) -> StreamingResponse:
    """Скачать единый PDF последних ревизий комплекта без TQR."""
    if not _SET_KEY_RE.fullmatch(set_key):
        raise ApiError(status_code=400, detail="Некорректный код комплекта.")
    service = deps.document_set_export_service
    if service is None:
        raise ApiError(status_code=503, detail="Экспорт комплекта недоступен.")
    loop = asyncio.get_running_loop()
    try:
        path, filename = await loop.run_in_executor(
            deps.preview_executor or deps.api_executor,
            service.build_merged_pdf,
            set_key,
        )
    except FileNotFoundError as exc:
        raise ApiError(status_code=404, detail=str(exc)) from exc
    return _stream_download(path, filename, "application/octet-stream")


router.include_router(document_preview_router)
router.include_router(document_archive_preview_router)
router.include_router(document_card_router)
router.include_router(document_pages_router)
