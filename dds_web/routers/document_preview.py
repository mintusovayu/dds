"""Native/editable file, archive and download endpoints."""

from __future__ import annotations

import asyncio
import mimetypes
import os
import tempfile
from pathlib import Path

from dds_core.application.archive_service import ArchiveError, ArchiveService, is_archive
from dds_core.application.memory_guard import (
    MemoryLimitError,
    archive_slot,
    check_memory_limit,
    preview_slot,
    reserve_memory,
)
from dds_core.application.office_preview_service import (
    NativePreview,
    OfficePreviewError,
    OfficePreviewService,
)
from dds_core.application.timeout_guard import run_with_timeout
from dds_core.domain import config as core_config
from dds_web.api_errors import ApiError, ErrorCode
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from ..context import DocumentDepsDep
from ..document_paths import resolve_editable_file, resolve_native_file, resolve_runtime_path
from ..schemas.documents import (
    EditableArchiveTreeResponse,
    EditableFilesResponse,
    EditablePreviewResponse,
)

router = APIRouter()


async def _read_office(path: Path, deps: DocumentDepsDep) -> NativePreview:
    """Read Office preview in the preview pool with a hard timeout."""
    try:
        check_memory_limit()
    except MemoryLimitError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    executor = getattr(deps, "preview_executor", None) or getattr(deps, "api_executor", None)
    if executor is None:
        return OfficePreviewService().read(path)
    loop = asyncio.get_running_loop()
    future = loop.run_in_executor(executor, OfficePreviewService().read, path)
    event_bus = getattr(deps, "event_bus", None)
    estimate = max(8 * 1024 * 1024, path.stat().st_size * 2)
    try:
        with reserve_memory(estimate):
            async with preview_slot():
                return await _await_office(future, event_bus, path)
    except MemoryLimitError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


async def _await_office(future: object, event_bus: object, path: Path) -> NativePreview:
    try:
        if event_bus is not None:
            return await run_with_timeout(
                future,  # type: ignore[arg-type]
                operation="office.preview",
                event_bus=event_bus,  # type: ignore[arg-type]
                context=path.name,
                recovery_action="Предпросмотр файла прерван по таймауту.",
            )
        timeout = core_config.OPERATION_TIMEOUTS.get("office.preview", 15.0)
        return await asyncio.wait_for(future, timeout=timeout)  # type: ignore[arg-type]
    except TimeoutError:
        raise HTTPException(
            status_code=504, detail="Предпросмотр файла не завершился."
        ) from None


@router.get(
    "/documents/{doc_id}/editable/files",
    response_model=EditableFilesResponse,
)
@router.get(
    "/documents/{doc_id}/native/files",
    response_model=EditableFilesResponse,
    include_in_schema=False,
)
async def native_document_files(
    doc_id: str,
    *,
    deps: DocumentDepsDep,
) -> dict:
    """List editable/native copies linked to a document."""
    repository = getattr(deps, "editable_file_repository", None)
    if repository is None:
        record = resolve_native_file(deps, doc_id)
        return {
            "files": [{
                "id": None,
                "doc_id": doc_id,
                "file_path": str(record),
                "file_name": record.name,
                "extension": record.suffix.lower(),
                "role": "primary_native",
                "variant": "",
                "is_primary": True,
                "file_size": record.stat().st_size if record.is_file() else 0,
                "match_kind": "exact",
                "confidence": 1.0,
                "updated_at": "",
            }]
        }
    return {"files": repository.list_for_doc(doc_id)}


@router.get(
    "/documents/{doc_id}/editable/preview",
    response_model=EditablePreviewResponse,
)
@router.get(
    "/documents/{doc_id}/native/preview",
    response_model=EditablePreviewResponse,
    include_in_schema=False,
)
async def native_document_preview(
    doc_id: str,
    file_id: int | None = Query(default=None, ge=1),
    *,
    deps: DocumentDepsDep,
) -> dict:
    """Return semantic HTML for DOCX/XLSX/XLS native files."""
    selected = file_id if isinstance(file_id, int) else None
    path = (
        resolve_editable_file(deps, doc_id, selected)
        if selected
        else resolve_native_file(deps, doc_id)
    )
    if is_archive(path):
        raise ApiError(422, ErrorCode.ARCHIVE_INVALID, "Archive preview must use archive entries")
    try:
        preview = await _read_office(path, deps)
        payload = preview.as_dict()
        payload["warnings"] = [
            str(getattr(warning, "message", warning))
            for warning in payload.get("warnings", [])
        ]
        return payload
    except OfficePreviewError as exc:
        raise ApiError(422, ErrorCode.PREVIEW_UNAVAILABLE, str(exc)) from exc


@router.get(
    "/documents/{doc_id}/editable/archive/tree",
    response_model=EditableArchiveTreeResponse,
    include_in_schema=False,
)
async def document_editable_archive_tree(
    doc_id: str,
    file_id: int | None = Query(default=None, ge=1),
    *,
    deps: DocumentDepsDep,
) -> dict:
    """List archive entries without persisting archive metadata."""
    try:
        if isinstance(file_id, int):
            path = resolve_editable_file(deps, doc_id, file_id)
        else:
            path = resolve_native_file(deps, doc_id)
            if not is_archive(path):
                repo = getattr(deps, "editable_file_repository", None)
                record = repo.archive_for_doc(doc_id) if repo is not None else None
                if record is None:
                    return {"available": False, "count": 0, "entries": []}
                path = resolve_runtime_path(deps, str(record[0]))
    except HTTPException as exc:
        if exc.status_code == 404:
            return {"available": False, "count": 0, "entries": []}
        raise
    if not is_archive(path):
        return {"available": False, "count": 0, "entries": []}
    service = ArchiveService(
        os.environ.get("DDS_DWG_ASSET_CACHE", Path(tempfile.gettempdir()) / "dds-dwg-assets")
    )
    try:
        executor = getattr(deps, "preview_executor", None) or getattr(deps, "api_executor", None)
        if executor is None:
            entries = [entry.as_dict() for entry in service.entries(path)]
        else:
            entries = await asyncio.get_running_loop().run_in_executor(
                executor,
                lambda: [entry.as_dict() for entry in service.entries(path)],
            )
    except ArchiveError as exc:
        raise ApiError(422, ErrorCode.PREVIEW_UNAVAILABLE, str(exc)) from exc
    return {"available": True, "count": len(entries), "entries": entries}


@router.get(
    "/documents/{doc_id}/editable/archives/{archive_id}/entries",
    response_model=EditableArchiveTreeResponse,
)
async def editable_archive_entries(
    doc_id: str,
    archive_id: int,
    *,
    deps: DocumentDepsDep,
) -> dict:
    return await document_editable_archive_tree(doc_id, file_id=archive_id, deps=deps)


@router.get(
    "/documents/{doc_id}/editable/archives/{archive_id}/entries/preview",
    response_model=EditablePreviewResponse,
)
async def editable_archive_entry_preview(
    doc_id: str,
    archive_id: int,
    path: str = Query(min_length=1, max_length=1024),
    *,
    deps: DocumentDepsDep,
) -> dict:
    return await native_archive_entry_preview(
        doc_id,
        file_id=archive_id,
        path=path,
        deps=deps,
    )


@router.get(
    "/documents/{doc_id}/native/editable/archive/entry",
    response_model=EditablePreviewResponse,
    include_in_schema=False,
)
async def native_archive_entry_preview(
    doc_id: str,
    file_id: int = Query(ge=1),
    path: str = Query(min_length=1, max_length=1024),
    *,
    deps: DocumentDepsDep,
) -> dict:
    """Extract and preview a supported file from a selected archive."""
    archive = resolve_editable_file(deps, doc_id, file_id)
    if not is_archive(archive):
        raise ApiError(422, ErrorCode.ARCHIVE_INVALID, "Выбранный файл не является архивом")
    service = ArchiveService(
        os.environ.get("DDS_DWG_ASSET_CACHE", Path(tempfile.gettempdir()) / "dds-dwg-assets")
    )
    try:
        executor = getattr(deps, "preview_executor", None) or getattr(deps, "api_executor", None)
        with reserve_memory(64 * 1024 * 1024):
            async with archive_slot():
                if executor is None:
                    extracted = service.extract(archive, path)
                else:
                    extracted = await asyncio.get_running_loop().run_in_executor(
                        executor, service.extract, archive, path
                    )
        preview = await _read_office(extracted, deps)
        payload = preview.as_dict()
        payload["warnings"] = [
            str(getattr(warning, "message", warning))
            for warning in payload.get("warnings", [])
        ]
        return payload
    except MemoryLimitError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (ArchiveError, OfficePreviewError) as exc:
        raise ApiError(422, ErrorCode.PREVIEW_UNAVAILABLE, str(exc)) from exc


@router.get(
    "/documents/{doc_id}/editable/archives/{archive_id}/entries/download",
)
async def editable_archive_entry_download(
    doc_id: str,
    archive_id: int,
    path: str = Query(min_length=1, max_length=1024),
    *,
    deps: DocumentDepsDep,
) -> FileResponse:
    """Download an extracted archive entry when preview is unavailable."""
    archive = resolve_editable_file(deps, doc_id, archive_id)
    if not is_archive(archive):
        raise ApiError(422, ErrorCode.ARCHIVE_INVALID, "Выбранный файл не является архивом")
    service = ArchiveService(
        os.environ.get("DDS_DWG_ASSET_CACHE", Path(tempfile.gettempdir()) / "dds-dwg-assets")
    )
    try:
        extracted = service.extract(archive, path)
    except ArchiveError as exc:
        raise ApiError(422, ErrorCode.PREVIEW_UNAVAILABLE, str(exc)) from exc
    media_type, _ = mimetypes.guess_type(str(extracted))
    return FileResponse(
        path=str(extracted),
        media_type=media_type or "application/octet-stream",
        filename=Path(path.replace("\\", "/")).name,
        content_disposition_type="attachment",
    )


@router.get("/documents/{doc_id}/editable/download")
@router.get("/documents/{doc_id}/native", include_in_schema=False)
async def download_native_document(
    doc_id: str,
    file_id: int | None = Query(default=None, ge=1),
    *,
    deps: DocumentDepsDep,
) -> FileResponse:
    """Скачивает редактируемую копию документа (DWG/XLS/DOCX и т.п.)."""
    selected = file_id if isinstance(file_id, int) else None
    file_path = (
        resolve_editable_file(deps, doc_id, selected)
        if selected
        else resolve_native_file(deps, doc_id)
    )
    media_type, _ = mimetypes.guess_type(str(file_path))
    if media_type is None:
        media_type = "application/octet-stream"
    return FileResponse(
        path=str(file_path),
        media_type=media_type,
        filename=file_path.name,
        content_disposition_type="attachment",
    )


