"""Native/editable file, archive and download endpoints."""

from __future__ import annotations

import asyncio
import mimetypes
import os
import tempfile
from pathlib import Path
from urllib.parse import quote

from dds_core.application.documents.office_pdf_preview_service import (
    OfficePdfError,
    OfficePdfPreviewService,
    OfficePdfQueueFullError,
    OfficePdfTimeoutError,
    PreparedOfficePdf,
)
from dds_core.application.documents.office_preview_service import (
    NativePreview,
    OfficePreviewError,
    OfficePreviewService,
)
from dds_core.application.memory_guard import (
    MemoryLimitError,
    archive_slot,
    check_memory_limit,
    preview_slot,
    reserve_memory,
)
from dds_core.application.timeout_guard import run_with_timeout
from dds_core.domain import config as core_config
from dds_core.domain.event_bus import IEventBus
from dds_web.api_errors import ApiError, ErrorCode
from dds_web.bootstrap.archive_factory import ArchiveError, ArchiveService, is_archive
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response

from ..context import DocumentDepsDep
from ..document_paths import resolve_editable_file, resolve_native_file, resolve_runtime_path
from ..pdf_page_pipeline import (
    PdfPageEncryptedError,
    PdfPageQueueFullError,
    render_pdf_page_png,
)
from ..schemas.documents import (
    EditableArchiveTreeResponse,
    EditableFilesResponse,
    EditablePreviewResponse,
)

router = APIRouter()

_OFFICE_PDF_SUFFIXES = {".doc", ".docx", ".xls", ".xlsx", ".xlsm"}


def _office_pdf_service(deps: DocumentDepsDep) -> OfficePdfPreviewService | None:
    service = deps.office_pdf_service
    return service if isinstance(service, OfficePdfPreviewService) else None


def _resolve_preview_path(path_doc_id: str, file_id: int | None, deps: DocumentDepsDep) -> Path:
    selected = file_id if isinstance(file_id, int) else None
    return (
        resolve_editable_file(deps, path_doc_id, selected)
        if selected
        else resolve_native_file(deps, path_doc_id)
    )


def _office_pdf_payload(
    doc_id: str,
    file_id: int | None,
    prepared: PreparedOfficePdf,
) -> dict:
    try:
        max_pages = int(os.environ.get("DDS_OFFICE_PREVIEW_PAGES", "10"))
    except ValueError:
        max_pages = 10
    max_pages = max(1, min(max_pages, prepared.page_count))
    query = f"?file_id={int(file_id)}" if isinstance(file_id, int) else ""
    base = f"/api/documents/{quote(str(doc_id), safe='')}/editable/pages"
    pages = [{"page": page, "url": f"{base}/{page}/render{query}"} for page in range(max_pages)]
    warnings: list[str] = []
    if prepared.page_count > max_pages:
        warnings.append(f"Показаны первые {max_pages} страниц.")
    return {
        "kind": "office_pdf",
        "provider": "libreoffice",
        "page_count": prepared.page_count,
        "pages": pages,
        "pdf_url": (f"/api/documents/{quote(str(doc_id), safe='')}/editable/preview.pdf{query}"),
        "warnings": warnings,
    }


def _archive_office_pdf_payload(
    doc_id: str,
    archive_id: int,
    entry_path: str,
    prepared: PreparedOfficePdf,
) -> dict:
    """Page URLs must address the archive entry, not its temporary file."""
    try:
        max_pages = int(os.environ.get("DDS_OFFICE_PREVIEW_PAGES", "10"))
    except ValueError:
        max_pages = 10
    max_pages = max(1, min(max_pages, prepared.page_count))
    query = "?path=" + quote(entry_path, safe="")
    base = (
        f"/api/documents/{quote(str(doc_id), safe='')}/editable/archives/"
        f"{int(archive_id)}/entries/pages"
    )
    pdf_url = (
        f"/api/documents/{quote(str(doc_id), safe='')}/editable/archives/"
        f"{int(archive_id)}/entries/preview.pdf{query}"
    )
    warnings: list[str] = []
    if prepared.page_count > max_pages:
        warnings.append(f"Показаны первые {max_pages} страниц.")
    return {
        "kind": "office_pdf",
        "provider": "libreoffice",
        "page_count": prepared.page_count,
        "pages": [
            {"page": page, "url": f"{base}/{page}/render{query}"}
            for page in range(max_pages)
        ],
        "pdf_url": pdf_url,
        "warnings": warnings,
    }


async def _extract_archive_entry(
    doc_id: str,
    archive_id: int,
    entry_path: str,
    deps: DocumentDepsDep,
) -> Path:
    archive = resolve_editable_file(deps, doc_id, archive_id)
    if not is_archive(archive):
        raise ApiError(422, ErrorCode.ARCHIVE_INVALID, "Выбранный файл не является архивом")
    service = ArchiveService(
        os.environ.get("DDS_DWG_ASSET_CACHE", Path(tempfile.gettempdir()) / "dds-dwg-assets")
    )
    executor = deps.preview_executor or deps.api_executor
    try:
        with reserve_memory(64 * 1024 * 1024):
            async with archive_slot():
                if executor is None:
                    return service.extract(archive, entry_path)
                return await asyncio.get_running_loop().run_in_executor(
                    executor, service.extract, archive, entry_path
                )
    except MemoryLimitError as exc:
        raise ApiError(status_code=503, detail=str(exc)) from exc
    except ArchiveError as exc:
        raise ApiError(422, ErrorCode.PREVIEW_UNAVAILABLE, str(exc)) from exc


async def _prepare_office_pdf(path: Path, deps: DocumentDepsDep) -> PreparedOfficePdf | None:
    """Return a prepared PDF, or ``None`` when native fallback should run."""
    service = _office_pdf_service(deps)
    if service is None:
        if path.suffix.lower() == ".doc":
            raise ApiError(
                422,
                ErrorCode.PREVIEW_UNAVAILABLE,
                "Для открытия DOC требуется LibreOffice.",
            )
        return None
    if path.suffix.lower() not in _OFFICE_PDF_SUFFIXES:
        return None
    try:
        return await service.prepare(path)
    except OfficePdfQueueFullError as exc:
        # The native renderer is cheap and safe; prefer it over a hard 503.
        if path.suffix.lower() == ".doc":
            raise ApiError(503, ErrorCode.PREVIEW_UNAVAILABLE, str(exc)) from exc
        return None
    except OfficePdfTimeoutError as exc:
        if path.suffix.lower() == ".doc":
            raise ApiError(504, ErrorCode.PREVIEW_UNAVAILABLE, str(exc)) from exc
        return None
    except OfficePdfError as exc:
        if path.suffix.lower() == ".doc":
            raise ApiError(422, ErrorCode.PREVIEW_UNAVAILABLE, str(exc)) from exc
        return None


async def _read_office(path: Path, deps: DocumentDepsDep) -> NativePreview:
    """Read Office preview in the preview pool with a hard timeout."""
    try:
        check_memory_limit()
    except MemoryLimitError as exc:
        raise ApiError(status_code=503, detail=str(exc)) from exc
    executor = deps.preview_executor or deps.api_executor
    if executor is None:
        return OfficePreviewService().read(path)
    loop = asyncio.get_running_loop()
    event_bus = deps.event_bus
    estimate = max(8 * 1024 * 1024, path.stat().st_size * 2)
    try:
        # Reserve memory and worker capacity BEFORE submitting to the
        # executor. Submitting first starts the Office reader immediately,
        # so the semaphore would only limit waiting, not actual CPU/RAM.
        with reserve_memory(estimate):
            async with preview_slot():
                future = loop.run_in_executor(executor, OfficePreviewService().read, path)
                return await _await_office(future, event_bus, path)
    except MemoryLimitError as exc:
        raise ApiError(status_code=503, detail=str(exc)) from exc


async def _await_office(
    future: asyncio.Future[NativePreview], event_bus: IEventBus | None, path: Path
) -> NativePreview:
    try:
        if event_bus is not None:
            return await run_with_timeout(
                future,
                operation="office.preview",
                event_bus=event_bus,
                context=path.name,
                recovery_action="Предпросмотр файла прерван по таймауту.",
            )
        timeout = core_config.OPERATION_TIMEOUTS.get("office.preview", 15.0)
        return await asyncio.wait_for(future, timeout=timeout)
    except TimeoutError:
        raise ApiError(status_code=504, detail="Предпросмотр файла не завершился.") from None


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
    repository = deps.editable_file_repository
    if repository is None:
        record = resolve_native_file(deps, doc_id)
        return {
            "files": [
                {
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
                }
            ]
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
    path = _resolve_preview_path(doc_id, selected, deps)
    if is_archive(path):
        raise ApiError(422, ErrorCode.ARCHIVE_INVALID, "Archive preview must use archive entries")
    prepared = await _prepare_office_pdf(path, deps)
    if prepared is not None:
        return _office_pdf_payload(doc_id, selected, prepared)
    try:
        preview = await _read_office(path, deps)
        payload = preview.as_dict()
        payload["warnings"] = [
            str(getattr(warning, "message", warning)) for warning in payload.get("warnings", [])
        ]
        return payload
    except OfficePreviewError as exc:
        raise ApiError(422, ErrorCode.PREVIEW_UNAVAILABLE, str(exc)) from exc


@router.get("/documents/{doc_id}/editable/preview.pdf")
async def editable_office_preview_pdf(
    doc_id: str,
    file_id: int | None = Query(default=None, ge=1),
    *,
    deps: DocumentDepsDep,
) -> FileResponse:
    """Return the cached PDF for an Office preview."""
    path = _resolve_preview_path(doc_id, file_id, deps)
    if is_archive(path):
        raise ApiError(422, ErrorCode.ARCHIVE_INVALID, "Archive preview must use archive entries")
    prepared = await _prepare_office_pdf(path, deps)
    if prepared is None:
        raise ApiError(422, ErrorCode.PREVIEW_UNAVAILABLE, "PDF предпросмотр недоступен.")
    return FileResponse(
        prepared.pdf_path,
        media_type="application/pdf",
        filename=f"{path.stem}.pdf",
        headers={"Cache-Control": "private, no-cache"},
    )


async def _render_prepared_office_page(
    prepared: PreparedOfficePdf,
    page_number: int,
    dpi: int,
    deps: DocumentDepsDep,
    request: Request,
    *,
    operation: str,
    context: str,
) -> Response:
    if page_number < 0 or page_number >= prepared.page_count:
        raise ApiError(
            status_code=400,
            detail=f"Номер страницы вне диапазона: 0–{prepared.page_count - 1}",
        )
    etag = f'"office-pdf-{prepared.cache_key}-{page_number}-{dpi}"'
    if request.headers.get("if-none-match") == etag:
        return Response(
            status_code=304,
            headers={"ETag": etag, "Cache-Control": "private, no-cache"},
        )
    text_extractor = deps.text_extractor
    if text_extractor is None:
        raise ApiError(status_code=503, detail="Рендер недоступен.")
    try:
        png = await render_pdf_page_png(
            text_extractor=text_extractor,
            executor=deps.preview_executor or deps.api_executor,
            render_cache=deps.render_cache,
            render_semaphore=deps.render_semaphore,
            event_bus=deps.event_bus,
            pdf_path=prepared.pdf_path,
            page_number=page_number,
            dpi=dpi,
            cache_key=(prepared.cache_key, page_number, dpi),
            operation=operation,
            context=context,
        )
    except PdfPageQueueFullError as exc:
        raise ApiError(status_code=503, detail=str(exc)) from exc
    except PdfPageEncryptedError as exc:
        raise ApiError(422, ErrorCode.PDF_ENCRYPTED, str(exc)) from exc
    except TimeoutError:
        raise ApiError(status_code=504, detail="Рендер не завершился.") from None
    except Exception as exc:
        raise ApiError(status_code=500, detail=f"Ошибка рендера: {exc}") from exc
    return Response(
        content=png,
        media_type="image/png",
        headers={"ETag": etag, "Cache-Control": "private, no-cache"},
    )


@router.get("/documents/{doc_id}/editable/pages/{page_number}/render")
async def editable_office_page(
    doc_id: str,
    page_number: int,
    file_id: int | None = Query(default=None, ge=1),
    dpi: int = Query(default=150, ge=72, le=300),
    *,
    deps: DocumentDepsDep,
    request: Request,
) -> Response:
    """Render one page of a LibreOffice-produced PDF to PNG."""
    path = _resolve_preview_path(doc_id, file_id, deps)
    if is_archive(path):
        raise ApiError(422, ErrorCode.ARCHIVE_INVALID, "Archive preview must use archive entries")
    service = _office_pdf_service(deps)
    if service is None:
        raise ApiError(status_code=503, detail="LibreOffice недоступен.")
    try:
        prepared = await service.prepare(path)
    except OfficePdfQueueFullError as exc:
        raise ApiError(status_code=503, detail=str(exc)) from exc
    except OfficePdfTimeoutError as exc:
        raise ApiError(status_code=504, detail=str(exc)) from exc
    except OfficePdfError as exc:
        raise ApiError(422, ErrorCode.PREVIEW_UNAVAILABLE, str(exc)) from exc
    return await _render_prepared_office_page(
        prepared, page_number, dpi, deps, request,
        operation="office.render", context=f"{doc_id}:{page_number}",
    )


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
                repo = deps.editable_file_repository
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
        executor = deps.preview_executor or deps.api_executor
        estimate = max(8 * 1024 * 1024, path.stat().st_size // 8)
        with reserve_memory(estimate):
            async with archive_slot():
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
    extracted = await _extract_archive_entry(doc_id, file_id, path, deps)
    prepared = await _prepare_office_pdf(extracted, deps)
    if prepared is not None:
        return _archive_office_pdf_payload(doc_id, file_id, path, prepared)
    try:
        preview = await _read_office(extracted, deps)
        payload = preview.as_dict()
        payload["warnings"] = [
            str(getattr(warning, "message", warning)) for warning in payload.get("warnings", [])
        ]
        return payload
    except OfficePreviewError as exc:
        raise ApiError(422, ErrorCode.PREVIEW_UNAVAILABLE, str(exc)) from exc


@router.get(
    "/documents/{doc_id}/editable/archives/{archive_id}/entries/pages/{page_number}/render",
)
async def editable_archive_entry_page(
    doc_id: str,
    archive_id: int,
    page_number: int,
    path: str = Query(min_length=1, max_length=1024),
    dpi: int = Query(default=150, ge=72, le=300),
    *,
    deps: DocumentDepsDep,
    request: Request,
) -> Response:
    """Render one LibreOffice page of an Office file extracted from an archive."""
    extracted = await _extract_archive_entry(doc_id, archive_id, path, deps)
    service = _office_pdf_service(deps)
    if service is None:
        raise ApiError(status_code=503, detail="LibreOffice недоступен.")
    try:
        prepared = await service.prepare(extracted)
    except OfficePdfQueueFullError as exc:
        raise ApiError(status_code=503, detail=str(exc)) from exc
    except OfficePdfTimeoutError as exc:
        raise ApiError(status_code=504, detail=str(exc)) from exc
    except OfficePdfError as exc:
        raise ApiError(422, ErrorCode.PREVIEW_UNAVAILABLE, str(exc)) from exc
    return await _render_prepared_office_page(
        prepared, page_number, dpi, deps, request,
        operation="office.archive.render",
        context=f"{doc_id}:archive:{archive_id}:{page_number}",
    )


@router.get(
    "/documents/{doc_id}/editable/archives/{archive_id}/entries/preview.pdf",
)
async def editable_archive_entry_preview_pdf(
    doc_id: str,
    archive_id: int,
    path: str = Query(min_length=1, max_length=1024),
    *,
    deps: DocumentDepsDep,
) -> FileResponse:
    """Return the cached LibreOffice PDF for an archive entry."""
    extracted = await _extract_archive_entry(doc_id, archive_id, path, deps)
    prepared = await _prepare_office_pdf(extracted, deps)
    if prepared is None:
        raise ApiError(422, ErrorCode.PREVIEW_UNAVAILABLE, "PDF предпросмотр недоступен.")
    return FileResponse(
        prepared.pdf_path,
        media_type="application/pdf",
        filename=f"{Path(path).stem}.pdf",
        headers={"Cache-Control": "private, no-cache"},
    )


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
